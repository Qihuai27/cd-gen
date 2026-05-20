"""Optional FastAPI server for tool calls."""

from __future__ import annotations

import os
from typing import Any, Dict

from ..schemas import ToolRequest
from ..tools import build_default_registry


def create_app():
    try:
        from fastapi import FastAPI, HTTPException
    except ImportError as exc:
        raise RuntimeError("Install the API extra first: pip install -e '.[api]'") from exc

    spec_path = os.environ.get("LONGCI_SPEC_PATH")
    imagery_path = os.environ.get("LONGCI_IMAGERY_PATH")
    tool_config_path = os.environ.get("LONGCI_TOOL_CONFIG_PATH")
    toolset_config_path = os.environ.get("LONGCI_TOOLSET_CONFIG")
    style_tool_config_path = os.environ.get("LONGCI_STYLE_TOOL_CONFIG")
    poetics_path = os.environ.get("LONGCI_POETICS_PATH") or os.environ.get("LONGCI_FANGCUN_PATH")
    poetics_config_dir = os.environ.get("LONGCI_POETICS_CONFIG_DIR") or os.environ.get("LONGCI_FANGCUN_CONFIG_DIR")
    poetics_data_dir = os.environ.get("LONGCI_POETICS_DATA_DIR") or os.environ.get("LONGCI_FANGCUN_DATA_DIR")
    registry = build_default_registry(
        spec_path=spec_path,
        imagery_path=imagery_path,
        external_tool_config_path=tool_config_path,
        toolset_config_path=toolset_config_path,
        poetics_path=poetics_path,
        poetics_config_dir=poetics_config_dir,
        poetics_data_dir=poetics_data_dir,
        poetics_genre=os.environ.get("LONGCI_POETICS_GENRE") or os.environ.get("LONGCI_FANGCUN_GENRE"),
        poetics_rhyme_book=os.environ.get("LONGCI_POETICS_RHYME_BOOK") or os.environ.get("LONGCI_FANGCUN_RHYME_BOOK"),
        poetics_ensure_longpu=_env_bool("LONGCI_POETICS_ENSURE_LONGPU", _env_bool("LONGCI_FANGCUN_ENSURE_LONGPU", True)),
        style_tool_config_path=style_tool_config_path,
    )

    app = FastAPI(title="LongCi Bench Tool API", version="0.1.0")

    @app.get("/health")
    def health() -> Dict[str, Any]:
        return {"status": "ok", "tools": registry.names()}

    @app.get("/tools")
    def tools() -> Dict[str, Any]:
        return {"tools": registry.model_tool_schemas()}

    @app.get("/tool-contracts")
    def tool_contracts() -> Dict[str, Any]:
        return registry.contract()

    @app.post("/tool-call")
    def run_tool_call(payload: Dict[str, Any]) -> Dict[str, Any]:
        try:
            return registry.run_mapping(payload).to_dict()
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/tool-batch")
    def run_tool_batch(payload: Dict[str, Any]) -> Dict[str, Any]:
        calls = payload.get("calls")
        if not isinstance(calls, list):
            raise HTTPException(status_code=400, detail="Payload must include a calls array")
        try:
            return {"responses": registry.call_many(calls)}
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/tools/{tool_name}")
    def run_tool(tool_name: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        try:
            request = ToolRequest.from_mapping(dict(payload, tool_name=tool_name))
            return registry.run(request).to_dict()
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    return app


def _env_bool(name: str, default: bool) -> bool:
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() not in {"0", "false", "no", "off", ""}
