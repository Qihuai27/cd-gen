"""Remote example lookup tools for ci rule references."""

from __future__ import annotations

import json
from typing import Any, Callable, Dict, Mapping, Optional
from urllib import error as urllib_error
from urllib import parse as urllib_parse
from urllib import request as urllib_request

from ..schemas import ToolRequest, ToolResponse, issue
from .base import Tool


REMOTE_EXAMPLE_SOURCE = "sjtuguoxue_checker"
DEFAULT_EXAMPLE_API_BASE_URL = "https://checker.sjtuguoxue.space/api"
EXAMPLE_LOOKUP_TOOL_NAME = "example_lookup"

FetchJSON = Callable[[str, Mapping[str, Any], float], Any]


class RemoteExampleLookupTool(Tool):
    name = EXAMPLE_LOOKUP_TOOL_NAME
    description = (
        "Reference tool: fetch example ci works for an exact remote rule name, "
        "or search remote rule names first. For examples mode, text must be only "
        "the exact rule name such as 水调歌头_龙谱_格一; "
        "for rules mode, text must be only a cipai/rule search query. Do not "
        "include title, theme, draft body, or explanation."
    )
    tool_group = "extra_tool"
    usage_stage = "reference"
    model_exposure = "extra"
    tags = ("examples", "reference", "network", "rule")

    def __init__(
        self,
        base_url: str = DEFAULT_EXAMPLE_API_BASE_URL,
        timeout: float = 15.0,
        default_genre: str = "Ci",
        default_limit: int = 3,
        fetch_json: Optional[FetchJSON] = None,
    ):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.default_genre = default_genre
        self.default_limit = default_limit
        self._fetch_json = fetch_json

    def input_schema(self) -> Dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "text": {
                    "type": "string",
                    "description": (
                        "In examples mode, only the exact rule name, e.g. 水调歌头_龙谱_格一. "
                        "In rules mode, only the cipai/rule search query. Never include a draft body, "
                        "title, prompt, or explanation."
                    ),
                },
                "metadata": {
                    "type": "object",
                    "properties": {
                        "mode": {
                            "type": "string",
                            "enum": ["examples", "rules"],
                            "description": "Use rules when the exact rule name is unknown; use examples after choosing a rule name.",
                        },
                        "rule_name": {
                            "type": "string",
                            "description": "Exact remote rule name. Overrides text in examples mode.",
                        },
                        "genre": {
                            "type": "string",
                            "enum": ["Shi", "Ci"],
                            "description": "Remote rule genre for rules mode. Use Ci for词 and Shi for诗.",
                        },
                        "limit": {
                            "type": "integer",
                            "description": "Maximum examples or rule candidates to return. Examples are capped at 10.",
                        },
                        "offset": {
                            "type": "integer",
                            "description": "Examples pagination offset, used only in examples mode.",
                        },
                    },
                },
            },
            "required": ["text"],
        }

    def run(self, request: ToolRequest) -> ToolResponse:
        metadata = request.metadata or {}
        mode = str(metadata.get("mode") or "examples")
        if mode == "rules":
            return self._run_rule_search(request)
        if mode == "examples":
            return self._run_examples(request)
        return ToolResponse(
            self.name,
            passed=False,
            issues=[
                issue(
                    "invalid_mode",
                    "metadata.mode must be 'examples' or 'rules'.",
                    expected="examples|rules",
                    actual=mode,
                )
            ],
            metadata={"source": REMOTE_EXAMPLE_SOURCE, "mode": mode},
        )

    def _run_examples(self, request: ToolRequest) -> ToolResponse:
        metadata = request.metadata or {}
        rule_name = str(metadata.get("rule_name") or request.text).strip()
        if not rule_name:
            return ToolResponse(
                self.name,
                passed=False,
                issues=[issue("missing_rule_name", "Provide an exact rule name in text or metadata.rule_name.")],
                metadata={"source": REMOTE_EXAMPLE_SOURCE, "mode": "examples"},
            )
        limit = _bounded_int(metadata.get("limit"), self.default_limit, minimum=1, maximum=10)
        offset = _bounded_int(metadata.get("offset"), 0, minimum=0, maximum=100000)
        try:
            data = self._get_json(
                "examples",
                {
                    "rule_name": rule_name,
                    "limit": limit,
                    "offset": offset,
                },
            )
        except RemoteExampleLookupError as exc:
            return _error_response(self.name, "examples", exc)

        if not isinstance(data, Mapping):
            return ToolResponse(
                self.name,
                passed=False,
                issues=[issue("remote_schema_error", "Examples endpoint returned an unexpected JSON shape.")],
                metadata={"source": REMOTE_EXAMPLE_SOURCE, "mode": "examples"},
            )
        results = [_normalize_example(item) for item in data.get("results", []) if isinstance(item, Mapping)]
        total = _bounded_int(data.get("total"), len(results), minimum=0, maximum=1000000)
        returned_rule = str(data.get("rule") or rule_name)
        returned_limit = _bounded_int(data.get("limit"), limit, minimum=1, maximum=10)
        returned_offset = _bounded_int(data.get("offset"), offset, minimum=0, maximum=100000)
        issues = []
        if not results:
            issues.append(
                issue(
                    "not_found",
                    "No examples were returned for the exact rule name and offset.",
                    rule_name=returned_rule,
                    total=total,
                    offset=offset,
                )
            )
        return ToolResponse(
            self.name,
            passed=bool(results),
            issues=issues,
            metrics={
                "result_count": len(results),
                "total": total,
                "limit": returned_limit,
                "offset": returned_offset,
            },
            metadata={
                "source": REMOTE_EXAMPLE_SOURCE,
                "mode": "examples",
                "rule_name": returned_rule,
                "query": rule_name,
                "examples": results,
                "results": results,
                "total": total,
                "limit": returned_limit,
                "offset": returned_offset,
            },
        )

    def _run_rule_search(self, request: ToolRequest) -> ToolResponse:
        metadata = request.metadata or {}
        query = request.text.strip()
        genre = _normalize_genre(metadata.get("genre") or self.default_genre)
        limit = _bounded_int(metadata.get("limit"), 20, minimum=1, maximum=50)
        try:
            data = self._get_json(
                "rules/list",
                {
                    "genre": genre,
                    "search": query,
                },
            )
        except RemoteExampleLookupError as exc:
            return _error_response(self.name, "rules", exc)

        raw_rules = data if isinstance(data, list) else []
        rules = [_normalize_rule(item) for item in raw_rules if isinstance(item, Mapping)]
        rules = rules[:limit]
        issues = [] if rules else [issue("not_found", "No remote rules matched the query.", query=query, genre=genre)]
        return ToolResponse(
            self.name,
            passed=bool(rules),
            issues=issues,
            metrics={"result_count": len(rules), "total": len(raw_rules), "limit": limit},
            metadata={
                "source": REMOTE_EXAMPLE_SOURCE,
                "mode": "rules",
                "genre": genre,
                "query": query,
                "rules": rules,
                "results": rules,
            },
        )

    def _get_json(self, path: str, params: Mapping[str, Any]) -> Any:
        if self._fetch_json:
            return self._fetch_json(path, params, self.timeout)
        query = urllib_parse.urlencode({key: value for key, value in params.items() if value is not None})
        url = f"{self.base_url}/{path.lstrip('/')}"
        if query:
            url = f"{url}?{query}"
        try:
            with urllib_request.urlopen(url, timeout=self.timeout) as response:
                body = response.read().decode("utf-8")
        except urllib_error.HTTPError as exc:
            message = _read_http_error(exc)
            raise RemoteExampleLookupError(f"HTTP {exc.code}: {message}", status_code=exc.code) from exc
        except urllib_error.URLError as exc:
            raise RemoteExampleLookupError(f"Network error: {exc.reason}") from exc
        except TimeoutError as exc:
            raise RemoteExampleLookupError("Network timeout") from exc
        try:
            return json.loads(body)
        except json.JSONDecodeError as exc:
            raise RemoteExampleLookupError("Remote service returned invalid JSON") from exc


class RemoteExampleLookupError(Exception):
    def __init__(self, message: str, status_code: Optional[int] = None):
        super().__init__(message)
        self.status_code = status_code


def _normalize_example(item: Mapping[str, Any]) -> Dict[str, Any]:
    content = str(item.get("content") or "")
    return {
        "id": item.get("id"),
        "title": str(item.get("title") or ""),
        "author": str(item.get("author") or ""),
        "dynasty": str(item.get("dynasty") or ""),
        "type": str(item.get("type") or ""),
        "content": content,
        "content_char_count": len([char for char in content if "\u4e00" <= char <= "\u9fff"]),
    }


def _normalize_rule(item: Mapping[str, Any]) -> Dict[str, Any]:
    return {
        "name": str(item.get("name") or ""),
        "genre": str(item.get("genre") or "Ci"),
        "cipai": item.get("cipai"),
        "char_count": item.get("char_count"),
        "first_line_rhyme": item.get("first_line_rhyme"),
        "start_tone": item.get("start_tone"),
    }


def _normalize_genre(value: Any) -> str:
    raw = str(value or "Ci").strip()
    if raw in {"Ci", "ci", "词"}:
        return "Ci"
    if raw in {"Shi", "shi", "诗"}:
        return "Shi"
    return raw


def _bounded_int(value: Any, default: int, minimum: int, maximum: int) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        number = default
    return min(max(number, minimum), maximum)


def _read_http_error(exc: urllib_error.HTTPError) -> str:
    try:
        body = exc.read().decode("utf-8")
    except Exception:
        return str(exc.reason)
    try:
        data = json.loads(body)
    except json.JSONDecodeError:
        return body[:200]
    if isinstance(data, Mapping) and data.get("error"):
        return str(data["error"])
    return body[:200]


def _error_response(tool_name: str, mode: str, exc: RemoteExampleLookupError) -> ToolResponse:
    return ToolResponse(
        tool_name,
        passed=False,
        issues=[
            issue(
                "remote_error",
                str(exc),
                status_code=exc.status_code,
            )
        ],
        metadata={"source": REMOTE_EXAMPLE_SOURCE, "mode": mode},
    )
