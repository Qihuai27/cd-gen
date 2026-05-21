"""Repeat-location and repair tool.

The first implementation keeps the backend deterministic so the contract can be
tested locally. API-fitted language backends can later replace the semantic and
candidate-generation steps without changing the ToolRequest/ToolResponse shape.
"""

from __future__ import annotations

import hashlib
from collections import defaultdict
from dataclasses import dataclass
from typing import Any, Callable, DefaultDict, Dict, List, Mapping, Optional, Sequence, Tuple

from ..schemas import ToolRequest, ToolResponse
from ..text import CharInfo, cjk_chars, count_cjk, normalized_cjk, span_from_char_window
from .base import Tool
from .repetition import RepetitionTool


REPEAT_REPAIR_TOOL_NAME = "repeat_repair"
SINGLE_CHAR_REPEAT_REPAIR_TOOL_NAME = "single_char_repeat_repair"
SUBSTRING_REPEAT_REPAIR_TOOL_NAME = "substring_repeat_repair"
_REPEAT_FIT_ALLOWED_METADATA_KEYS = {"target_sentence"}


@dataclass(frozen=True)
class SentenceSegment:
    sentence_index: int
    start: int
    end: int
    text: str
    cjk_start_1based: int
    cjk_end_1based: int


class RepeatRepairTool(Tool):
    name = REPEAT_REPAIR_TOOL_NAME
    description = (
        "Locate repeated CJK substrings, bind each repair target to its sentence "
        "and available prosody rule window, then return candidate rewrites."
    )
    tool_group = "repair_tool"
    usage_stage = "repair"
    model_exposure = "extra"
    tags = ("repetition", "repair", "api_fitted_language_tool")

    def __init__(
        self,
        repetition_tool: Optional[Tool] = None,
        rule_tool: Optional[Tool] = None,
        judou_tool: Optional[Tool] = None,
        prosody_tool: Optional[Tool] = None,
        default_min_ngram: int = 2,
        default_max_ngram: int = 6,
        max_repetitions: int = 20,
        max_candidates_per_target: int = 3,
    ):
        self.repetition_tool = repetition_tool or RepetitionTool()
        self.rule_tool = rule_tool
        self.judou_tool = judou_tool
        self.prosody_tool = prosody_tool
        self.default_min_ngram = default_min_ngram
        self.default_max_ngram = default_max_ngram
        self.max_repetitions = max_repetitions
        self.max_candidates_per_target = max_candidates_per_target

    def input_schema(self) -> Dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "text": {
                    "type": "string",
                    "description": "Ci body text to repair. Do not include title, cipai label, prompt, notes, or explanation.",
                },
                "cipai": {"type": "string", "description": "Cipai name used to fetch local rule windows."},
                "metadata": {
                    "type": "object",
                    "properties": {
                        "ngram_size": {
                            "type": "integer",
                            "description": "Exact repeated substring length to locate. Defaults to min/max search.",
                        },
                        "min_ngram_size": {"type": "integer", "description": "Minimum substring length, default 2."},
                        "max_ngram_size": {"type": "integer", "description": "Maximum substring length, default 6."},
                        "min_occurrences": {"type": "integer", "description": "Minimum occurrences, default 2."},
                        "forbid_single_char_repetition": {
                            "type": "boolean",
                            "description": "When true, search and final repetition validation include repeated single CJK characters.",
                        },
                        "final_check_min_ngram_size": {
                            "type": "integer",
                            "description": "Minimum repeated-unit length for validating candidate patched text.",
                        },
                        "final_check_max_ngram_size": {
                            "type": "integer",
                            "description": "Maximum repeated-unit length for validating candidate patched text.",
                        },
                        "target_occurrence": {
                            "type": "string",
                            "description": "Which occurrences to repair: later_occurrences or all_occurrences.",
                        },
                        "validation_only": {
                            "type": "boolean",
                            "description": "When true, passed is false whenever repetitions are found, while repair suggestions are still returned.",
                        },
                        "fail_on_repetition": {
                            "type": "boolean",
                            "description": "Alias of validation_only for final validation toolsets.",
                        },
                        "auto_repetition_by_form_length": {
                            "type": "boolean",
                            "description": "When true, use single-character repair/checking for short forms and 2+ character repair/checking for long forms.",
                        },
                        "single_char_repetition_max_chars": {
                            "type": "integer",
                            "description": "Maximum form length that should use single-character repetition repair/checking; default 60.",
                        },
                    },
                },
            },
            "required": ["text"],
        }

    def output_schema(self) -> Dict[str, Any]:
        schema = super().output_schema()
        schema["properties"]["metadata"]["description"] = (
            "Includes repetitions, repair_targets, candidates, best_candidate, rule, and backend status."
        )
        return schema

    def run(self, request: ToolRequest) -> ToolResponse:
        metadata = request.metadata or {}
        chars = cjk_chars(request.text)
        rule_summary, backend_issues = self._load_rule_summary(request)
        form_char_count = _form_char_count(rule_summary, len(chars))
        min_ngram, max_ngram = self._ngram_range(metadata, form_char_count)
        final_min_ngram, final_max_ngram = self._final_repetition_range(
            metadata,
            min_ngram,
            max_ngram,
            form_char_count,
        )
        min_occurrences = _positive_int(metadata.get("min_occurrences"), 2)
        segments = self._sentence_segments(request.text, chars, rule_summary)

        groups = self._locate_repetitions(chars, min_ngram, max_ngram, min_occurrences)
        repetitions = [
            self._build_repetition(group_index, substring, starts, chars, segments, len(substring))
            for group_index, (substring, starts) in enumerate(groups, start=1)
        ]
        repair_targets = self._build_repair_targets(repetitions, rule_summary, metadata)
        candidates = self._build_candidates(request, repair_targets, final_min_ngram, final_max_ngram)
        validation_only = _bool(metadata.get("validation_only"), _bool(metadata.get("fail_on_repetition"), False))

        issues = list(backend_issues)
        for repetition in repetitions:
            issues.append(
                {
                    "type": "repeat_repair_target",
                    "message": "Repeated substring located for repair.",
                    "substring": repetition["substring"],
                    "ngram_size": repetition["ngram_size"],
                    "occurrence_count": repetition["occurrence_count"],
                    "spans": [occurrence["span"] for occurrence in repetition["occurrences"]],
                }
            )
        if repetitions and not candidates:
            issues.append(
                {
                    "type": "no_repair_candidate",
                    "message": "Repeated substrings were found, but no candidate rewrite satisfied the local constraints.",
                }
            )

        best_candidate = candidates[0] if candidates else None
        metrics = {
            "total_cjk_chars": len(chars),
            "repetition_count": len(repetitions),
            "repair_target_count": len(repair_targets),
            "candidate_count": len(candidates),
            "validated_candidate_count": sum(1 for candidate in candidates if candidate["validation"]["passed"]),
            "content_repetition_rate": self._content_repetition_rate(repetitions, len(chars)),
            "final_repetition_min_ngram_size": final_min_ngram,
            "final_repetition_max_ngram_size": final_max_ngram,
        }
        return ToolResponse(
            self.name,
            passed=not repetitions if validation_only else (not repetitions or bool(candidates)),
            issues=issues,
            metrics=metrics,
            metadata={
                "operation": self.name,
                "schema_version": "0.1",
                "backend": "local_deterministic",
                "cache_key": _cache_key(request.text, request.cipai, metadata),
                "input": {
                    "ngram_size": metadata.get("ngram_size"),
                    "min_ngram_size": min_ngram,
                    "max_ngram_size": max_ngram,
                    "min_occurrences": min_occurrences,
                    "forbid_single_char_repetition": _bool(metadata.get("forbid_single_char_repetition"), False),
                    "auto_repetition_by_form_length": _bool(metadata.get("auto_repetition_by_form_length"), False),
                    "single_char_repetition_max_chars": _positive_int(
                        metadata.get("single_char_repetition_max_chars"),
                        60,
                    ),
                    "form_char_count": form_char_count,
                    "final_check_min_ngram_size": final_min_ngram,
                    "final_check_max_ngram_size": final_max_ngram,
                    "validation_only": validation_only,
                    "target_occurrence": metadata.get("target_occurrence") or "later_occurrences",
                },
                "rule": rule_summary,
                "repetitions": repetitions,
                "repair_targets": repair_targets,
                "candidates": candidates,
                "best_candidate": best_candidate,
                "results": candidates,
            },
        )

    def _ngram_range(self, metadata: Mapping[str, Any], form_char_count: int) -> Tuple[int, int]:
        exact = metadata.get("ngram_size")
        if exact is not None:
            ngram_size = _positive_int(exact, self.default_min_ngram)
            return ngram_size, ngram_size
        default_min = (
            1
            if _bool(metadata.get("forbid_single_char_repetition"), False)
            or _single_char_for_form(metadata, form_char_count)
            else self.default_min_ngram
        )
        min_ngram = _positive_int(metadata.get("min_ngram_size"), default_min)
        max_ngram = _positive_int(metadata.get("max_ngram_size"), self.default_max_ngram)
        if max_ngram < min_ngram:
            max_ngram = min_ngram
        return min_ngram, max_ngram

    def _final_repetition_range(
        self,
        metadata: Mapping[str, Any],
        search_min_ngram: int,
        search_max_ngram: int,
        form_char_count: int,
    ) -> Tuple[int, int]:
        default_min = (
            1
            if search_min_ngram == 1
            or _bool(metadata.get("forbid_single_char_repetition"), False)
            or _single_char_for_form(metadata, form_char_count)
            else 2
        )
        final_min = _positive_int(metadata.get("final_check_min_ngram_size"), default_min)
        final_max = _positive_int(
            metadata.get("final_check_max_ngram_size"),
            max(search_max_ngram, self.default_max_ngram, final_min),
        )
        if final_max < final_min:
            final_max = final_min
        return final_min, final_max

    def _load_rule_summary(self, request: ToolRequest) -> Tuple[Optional[Dict[str, Any]], List[Dict[str, Any]]]:
        if not self.rule_tool:
            return None, []
        cipai = request.cipai or request.metadata.get("cipai")
        if not cipai:
            return None, [
                {
                    "type": "missing_cipai_for_rule_window",
                    "message": "No cipai was supplied, so repeat repair could not fetch a prosody rule window.",
                }
            ]
        try:
            response = self.rule_tool.run(ToolRequest(self.rule_tool.name, str(cipai), cipai=str(cipai)))
        except Exception as exc:  # pragma: no cover - defensive boundary around optional backend
            return None, [{"type": "rule_backend_error", "message": str(exc)}]
        if not response.passed:
            return None, response.issues or [{"type": "rule_lookup_failed", "message": "Rule lookup failed."}]
        rule = response.metadata.get("rule")
        return (dict(rule) if isinstance(rule, Mapping) else None), []

    def _locate_repetitions(
        self,
        chars: Sequence[CharInfo],
        min_ngram: int,
        max_ngram: int,
        min_occurrences: int,
    ) -> List[Tuple[str, List[int]]]:
        groups: List[Tuple[str, List[int]]] = []
        total = len(chars)
        for ngram_size in range(max_ngram, min_ngram - 1, -1):
            seen: DefaultDict[str, List[int]] = defaultdict(list)
            for start in range(0, max(total - ngram_size + 1, 0)):
                key = "".join(info.char for info in chars[start : start + ngram_size])
                seen[key].append(start)
            repeated = [(key, starts) for key, starts in seen.items() if len(starts) >= min_occurrences]
            repeated.sort(key=lambda item: (len(item[1]), len(item[0]), item[0]), reverse=True)
            groups.extend(repeated)
            if len(groups) >= self.max_repetitions:
                break
        return groups[: self.max_repetitions]

    def _build_repetition(
        self,
        group_index: int,
        substring: str,
        starts: Sequence[int],
        chars: Sequence[CharInfo],
        segments: Sequence[SentenceSegment],
        ngram_size: int,
    ) -> Dict[str, Any]:
        occurrences = []
        for occurrence_index, start in enumerate(starts, start=1):
            span = span_from_char_window(list(chars), start, ngram_size).to_dict()
            char_start = start + 1
            segment = _segment_for_char(segments, char_start)
            semantic = _semantic_label(substring, segment.text if segment else "")
            occurrences.append(
                {
                    "occurrence_id": f"r{group_index}_o{occurrence_index}",
                    "occurrence_index": occurrence_index,
                    "char_start_1based": char_start,
                    "char_end_1based": start + ngram_size,
                    "span": span,
                    "sentence_index": segment.sentence_index if segment else None,
                    "sentence_text": segment.text if segment else "",
                    "meaning": semantic["meaning"],
                    "semantic_role": semantic["role"],
                }
            )
        return {
            "repetition_id": f"r{group_index}",
            "substring": substring,
            "ngram_size": ngram_size,
            "occurrence_count": len(occurrences),
            "occurrences": occurrences,
        }

    def _sentence_segments(
        self,
        text: str,
        chars: Sequence[CharInfo],
        rule_summary: Optional[Mapping[str, Any]],
    ) -> List[SentenceSegment]:
        counts = list(rule_summary.get("sentence_char_counts") or []) if rule_summary else []
        if counts and sum(_positive_int(item, 0) for item in counts) <= len(chars):
            return _segments_from_rule_counts(text, chars, counts)
        return _segments_from_punctuation(text, chars)

    def _build_repair_targets(
        self,
        repetitions: Sequence[Mapping[str, Any]],
        rule_summary: Optional[Mapping[str, Any]],
        metadata: Mapping[str, Any],
    ) -> List[Dict[str, Any]]:
        repair_all = metadata.get("target_occurrence") == "all_occurrences"
        targets: List[Dict[str, Any]] = []
        for repetition in repetitions:
            occurrences = repetition["occurrences"] if repair_all else repetition["occurrences"][1:]
            for occurrence in occurrences:
                target = {
                    "target_id": f"{repetition['repetition_id']}:{occurrence['occurrence_id']}",
                    "repetition_id": repetition["repetition_id"],
                    "substring": repetition["substring"],
                    "ngram_size": repetition["ngram_size"],
                    "occurrence": occurrence,
                    "repair_window": _repair_window(occurrence, repetition["ngram_size"], rule_summary, repetition["substring"]),
                }
                targets.append(target)
        return targets

    def _build_candidates(
        self,
        request: ToolRequest,
        targets: Sequence[Mapping[str, Any]],
        final_min_ngram: int,
        final_max_ngram: int,
    ) -> List[Dict[str, Any]]:
        candidates: List[Dict[str, Any]] = []
        for target in targets:
            substring = str(target["substring"])
            occurrence = target["occurrence"]
            span = occurrence["span"]
            replacements = _replacement_pool(substring, occurrence.get("semantic_role", ""))
            filtered = [
                replacement
                for replacement in replacements
                if len(replacement) == target["ngram_size"] and replacement != substring
            ][: self.max_candidates_per_target]
            for replacement_index, replacement in enumerate(filtered, start=1):
                patched_text = request.text[: span["start"]] + replacement + request.text[span["end"] :]
                validation = self._validate_candidate(request, patched_text, final_min_ngram, final_max_ngram)
                candidate = {
                    "candidate_id": f"{target['target_id']}:c{replacement_index}",
                    "target_id": target["target_id"],
                    "target_occurrence_id": occurrence["occurrence_id"],
                    "source": substring,
                    "replacement": replacement,
                    "patched_text": patched_text,
                    "slot": {
                        "span": span,
                        "sentence_index": occurrence.get("sentence_index"),
                        "sentence_text": occurrence.get("sentence_text"),
                    },
                    "style_score": 0.5,
                    "semantic_preservation": _semantic_preservation_score(substring, replacement),
                    "prosody_compatibility": _prosody_compatibility(validation),
                    "repetition_reduction": validation["repetition_reduction"],
                    "validation": validation,
                    "repair_window": target["repair_window"],
                }
                candidates.append(candidate)
        candidates.sort(
            key=lambda item: (
                item["validation"]["passed"],
                item["repetition_reduction"],
                item["semantic_preservation"],
                item["prosody_compatibility"],
            ),
            reverse=True,
        )
        return candidates

    def _validate_candidate(
        self,
        request: ToolRequest,
        patched_text: str,
        final_min_ngram: int,
        final_max_ngram: int,
    ) -> Dict[str, Any]:
        repetition_tool = RepetitionTool(min_ngram=final_min_ngram, max_ngram=final_max_ngram)
        repetition_response = repetition_tool.run(ToolRequest("repetition", patched_text, cipai=request.cipai))
        repetition_passed = repetition_response.passed
        judou_passed = self._optional_validation(self.judou_tool, request, patched_text)
        prosody_passed = self._optional_validation(self.prosody_tool, request, patched_text)
        passed = repetition_passed and judou_passed is not False and prosody_passed is not False
        before_rate = repetition_tool.run(ToolRequest("repetition", request.text, cipai=request.cipai)).metrics.get(
            "content_repetition_rate", 0.0
        )
        after_rate = repetition_response.metrics.get("content_repetition_rate", 0.0)
        return {
            "passed": passed,
            "repetition_passed": repetition_passed,
            "final_repetition_min_ngram_size": final_min_ngram,
            "final_repetition_max_ngram_size": final_max_ngram,
            "judou_passed": judou_passed,
            "prosody_passed": prosody_passed,
            "repetition_issue_count": repetition_response.metrics.get("repeated_substring_count", 0),
            "repetition_rate_before": before_rate,
            "repetition_rate_after": after_rate,
            "repetition_reduction": max(0.0, float(before_rate or 0.0) - float(after_rate or 0.0)),
        }

    def _optional_validation(self, tool: Optional[Tool], request: ToolRequest, text: str) -> Optional[bool]:
        if not tool or not request.cipai:
            return None
        try:
            return tool.run(ToolRequest(tool.name, text, cipai=request.cipai)).passed
        except Exception:  # pragma: no cover - validation tools are optional adapters
            return None

    def _content_repetition_rate(self, repetitions: Sequence[Mapping[str, Any]], total_chars: int) -> float:
        if not total_chars:
            return 0.0
        repeated_units = 0
        for repetition in repetitions:
            repeated_units += int(repetition["ngram_size"]) * max(0, int(repetition["occurrence_count"]) - 1)
        return repeated_units / total_chars


class _RepeatFittedRepairTool(Tool):
    """Strict repeat-repair entrypoint for API-fitted candidate generation.

    The public input stays intentionally small: complete text, cipai, and the
    target sentence. This tool derives rule windows and repeat context itself
    before calling the fitting backend, then validates returned candidates with
    local rule tools.
    """

    tool_group = "repair_tool"
    usage_stage = "repair"
    model_exposure = "extra"
    tags = ("repetition", "repair", "api_fitted_language_tool", "clean_input")
    repeat_kind = "repeat"
    min_ngram_size = 1
    max_ngram_size = 6

    def __init__(
        self,
        rule_tool: Optional[Tool] = None,
        judou_tool: Optional[Tool] = None,
        prosody_tool: Optional[Tool] = None,
        rhyme_repeat_tool: Optional[Tool] = None,
        fitting_backend: Optional[Callable[[Mapping[str, Any]], Mapping[str, Any]]] = None,
        max_candidates: int = 3,
    ):
        self.rule_tool = rule_tool
        self.judou_tool = judou_tool
        self.prosody_tool = prosody_tool
        self.rhyme_repeat_tool = rhyme_repeat_tool
        self.fitting_backend = fitting_backend
        self.max_candidates = max_candidates
        self._rule_loader = RepeatRepairTool(rule_tool=rule_tool)

    def input_schema(self) -> Dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "text": {
                    "type": "string",
                    "description": "Complete ci body text. Do not send a fragment as text.",
                },
                "cipai": {
                    "type": "string",
                    "description": "Cipai name. Required so the tool can derive the rule window internally.",
                },
                "metadata": {
                    "type": "object",
                    "properties": {
                        "target_sentence": {
                            "type": "string",
                            "description": "The exact sentence to consider for repair. Do not include tone pattern, rhyme, char count, rule window, or other constraints.",
                        }
                    },
                    "required": ["target_sentence"],
                    "additionalProperties": False,
                },
            },
            "required": ["text", "cipai", "metadata"],
        }

    def output_schema(self) -> Dict[str, Any]:
        schema = super().output_schema()
        schema["properties"]["metadata"]["description"] = (
            "Includes clean-input target resolution, derived repeat targets, API decision, "
            "validated candidate sentences, and local validation results."
        )
        return schema

    def run(self, request: ToolRequest) -> ToolResponse:
        illegal_keys = sorted(key for key in request.metadata if key not in _REPEAT_FIT_ALLOWED_METADATA_KEYS)
        if illegal_keys:
            return ToolResponse(
                self.name,
                passed=False,
                issues=[
                    {
                        "type": "illegal_external_constraint",
                        "message": "Repeat fitting tools only accept metadata.target_sentence from callers.",
                        "illegal_keys": illegal_keys,
                    }
                ],
                metrics={},
                metadata={"allowed_metadata_keys": sorted(_REPEAT_FIT_ALLOWED_METADATA_KEYS)},
            )
        if not request.cipai:
            return ToolResponse(
                self.name,
                passed=False,
                issues=[
                    {
                        "type": "missing_cipai",
                        "message": "A cipai is required so the tool can derive prosody constraints internally.",
                    }
                ],
                metrics={},
                metadata={},
            )
        target_sentence = str(request.metadata.get("target_sentence") or "").strip()
        if not target_sentence:
            return ToolResponse(
                self.name,
                passed=False,
                issues=[{"type": "missing_target_sentence", "message": "metadata.target_sentence is required."}],
                metrics={},
                metadata={},
            )

        rule_summary, rule_issues = self._rule_loader._load_rule_summary(request)
        if rule_issues or not rule_summary:
            return ToolResponse(
                self.name,
                passed=False,
                issues=rule_issues
                or [
                    {
                        "type": "rule_backend_required",
                        "message": "A local rule backend is required before API-fitted repeat repair can run.",
                    }
                ],
                metrics={},
                metadata={},
            )

        chars = cjk_chars(request.text)
        segments = self._rule_loader._sentence_segments(request.text, chars, rule_summary)
        target_resolution = _resolve_target_sentence(segments, target_sentence)
        if target_resolution["issue"]:
            return ToolResponse(
                self.name,
                passed=False,
                issues=[target_resolution["issue"]],
                metrics={},
                metadata={
                    "target_sentence": target_sentence,
                    "candidate_sentences": [
                        {"sentence_index_1based": segment.sentence_index, "text": segment.text}
                        for segment in segments
                    ],
                },
            )
        target_segment = target_resolution["segment"]
        repeat_targets, repetitions = self._select_repeat_targets(chars, segments, target_segment, rule_summary)
        fit_payload = {
            "task": f"{self.repeat_kind}_repeat_decision_and_rewrite",
            "repeat_kind": self.repeat_kind,
            "full_text": request.text,
            "cipai": request.cipai,
            "target_sentence": target_segment.text,
            "target_sentence_index_1based": target_segment.sentence_index,
            "local_context": _local_context(segments, target_segment),
            "repeat_targets": repeat_targets,
            "rule_window": _sentence_rule_window(target_segment, rule_summary),
            "output_schema": {
                "action": "allow|repair",
                "reason_code": "string",
                "candidates": [{"sentence": "string", "risk": "low|medium|high"}],
            },
        }

        if not repeat_targets:
            return ToolResponse(
                self.name,
                passed=True,
                issues=[],
                metrics={"repeat_target_count": 0, "validated_candidate_count": 0},
                metadata={
                    "repeat_kind": self.repeat_kind,
                    "target_sentence": _target_sentence_metadata(target_segment),
                    "repeat_targets": [],
                    "api_decision": {"action": "allow", "reason_code": "no_repeat_target"},
                    "validated_candidates": [],
                    "best_candidate": None,
                },
            )

        api_decision = self._call_fitting_backend(fit_payload)
        action = str(api_decision.get("action") or "repair")
        raw_candidates = _candidate_sentences(api_decision.get("candidates"), self.max_candidates)
        validated_candidates = [
            self._validate_candidate_sentence(request, target_segment, candidate, rule_summary)
            for candidate in raw_candidates
        ]
        passed_candidates = [candidate for candidate in validated_candidates if candidate["validation"]["passed"]]

        issues: List[Dict[str, Any]] = []
        passed = True
        if action == "repair" and not passed_candidates:
            passed = False
            issues.append(
                {
                    "type": "candidate_validation_failed",
                    "message": "API candidates did not pass local judou/prosody/rhyme/repetition validation.",
                }
            )

        return ToolResponse(
            self.name,
            passed=passed,
            issues=issues,
            metrics={
                "repeat_target_count": len(repeat_targets),
                "candidate_count": len(raw_candidates),
                "validated_candidate_count": len(passed_candidates),
            },
            metadata={
                "repeat_kind": self.repeat_kind,
                "target_sentence": _target_sentence_metadata(target_segment),
                "repeat_targets": repeat_targets,
                "repetitions": repetitions,
                "api_decision": {
                    "action": action,
                    "reason_code": str(api_decision.get("reason_code") or ""),
                    "backend": str(api_decision.get("backend") or "local_deterministic_fit"),
                },
                "validated_candidates": passed_candidates,
                "rejected_candidates": [
                    candidate for candidate in validated_candidates if not candidate["validation"]["passed"]
                ],
                "best_candidate": passed_candidates[0] if passed_candidates else None,
            },
        )

    def _select_repeat_targets(
        self,
        chars: Sequence[CharInfo],
        segments: Sequence[SentenceSegment],
        target_segment: SentenceSegment,
        rule_summary: Mapping[str, Any],
    ) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
        raise NotImplementedError

    def _call_fitting_backend(self, payload: Mapping[str, Any]) -> Dict[str, Any]:
        if self.fitting_backend is not None:
            response = self.fitting_backend(payload)
            return dict(response or {})
        return _local_repeat_fit(payload, max_candidates=self.max_candidates)

    def _validate_candidate_sentence(
        self,
        request: ToolRequest,
        target_segment: SentenceSegment,
        candidate: Mapping[str, Any],
        rule_summary: Mapping[str, Any],
    ) -> Dict[str, Any]:
        sentence = str(candidate.get("sentence") or "").strip()
        patched_text = request.text[: target_segment.start] + sentence + request.text[target_segment.end :]
        expected_char_count = target_segment.cjk_end_1based - target_segment.cjk_start_1based + 1
        char_count_passed = count_cjk(sentence) == expected_char_count
        judou = self._optional_tool_response(self.judou_tool, request, patched_text)
        prosody = self._optional_tool_response(self.prosody_tool, request, patched_text)
        rhyme_repeat = self._optional_tool_response(self.rhyme_repeat_tool, request, patched_text)
        repeat_target_resolved = self._repeat_target_resolved(patched_text, target_segment.sentence_index, sentence, rule_summary)
        passed = (
            bool(sentence)
            and char_count_passed
            and repeat_target_resolved
            and _optional_passed(judou)
            and _optional_passed(prosody)
            and _optional_passed(rhyme_repeat)
        )
        return {
            "sentence": sentence,
            "risk": candidate.get("risk"),
            "patched_text": patched_text,
            "validation": {
                "passed": passed,
                "sentence_char_count_passed": char_count_passed,
                "expected_sentence_char_count": expected_char_count,
                "actual_sentence_char_count": count_cjk(sentence),
                "repeat_target_resolved": repeat_target_resolved,
                "check_judou": _response_passed(judou),
                "check_prosody": _response_passed(prosody),
                "check_rhyme_repeat": _response_passed(rhyme_repeat),
            },
        }

    def _optional_tool_response(
        self,
        tool: Optional[Tool],
        request: ToolRequest,
        text: str,
    ) -> Optional[ToolResponse]:
        if not tool:
            return None
        try:
            return tool.run(ToolRequest(tool.name, text, cipai=request.cipai))
        except Exception:  # pragma: no cover - defensive around optional adapters
            return ToolResponse(tool.name, passed=False, issues=[{"type": "validation_backend_error"}])

    def _repeat_target_resolved(
        self,
        patched_text: str,
        target_sentence_index: int,
        candidate_sentence: str,
        rule_summary: Mapping[str, Any],
    ) -> bool:
        chars = cjk_chars(patched_text)
        segments = self._rule_loader._sentence_segments(patched_text, chars, rule_summary)
        if target_sentence_index < 1 or target_sentence_index > len(segments):
            return False
        target_segment = segments[target_sentence_index - 1]
        targets, _ = self._select_repeat_targets(chars, segments, target_segment, rule_summary)
        return not targets


class SingleCharRepeatRepairTool(_RepeatFittedRepairTool):
    name = SINGLE_CHAR_REPEAT_REPAIR_TOOL_NAME
    description = (
        "Repair single-character repetition for one target sentence. Public input is only the full ci body, "
        "cipai, and metadata.target_sentence; the tool derives all rule windows internally."
    )
    repeat_kind = "single_char"
    min_ngram_size = 1
    max_ngram_size = 1

    def _select_repeat_targets(
        self,
        chars: Sequence[CharInfo],
        segments: Sequence[SentenceSegment],
        target_segment: SentenceSegment,
        rule_summary: Mapping[str, Any],
    ) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
        substring_groups = _longest_substring_repetitions(chars, segments, max_ngram_size=6)
        covered_positions = _covered_char_positions(substring_groups)
        seen: DefaultDict[str, List[int]] = defaultdict(list)
        for index, info in enumerate(chars):
            if index not in covered_positions:
                seen[info.char].append(index)
        groups = [(char, starts) for char, starts in seen.items() if len(starts) >= 2]
        groups.sort(key=lambda item: (len(item[1]), item[0]), reverse=True)
        repetitions = [
            self._rule_loader._build_repetition(index, char, starts, chars, segments, 1)
            for index, (char, starts) in enumerate(groups, start=1)
        ]
        targets = _targets_for_segment(repetitions, segments, target_segment, self.repeat_kind, rule_summary)
        for target in targets:
            target["covered_by_substring_repeat"] = False
        return targets, repetitions


class SubstringRepeatRepairTool(_RepeatFittedRepairTool):
    name = SUBSTRING_REPEAT_REPAIR_TOOL_NAME
    description = (
        "Repair repeated CJK substrings of length 2 or more for one target sentence. Public input is only "
        "the full ci body, cipai, and metadata.target_sentence; single-character repetition is excluded."
    )
    repeat_kind = "substring"
    min_ngram_size = 2
    max_ngram_size = 6

    def _select_repeat_targets(
        self,
        chars: Sequence[CharInfo],
        segments: Sequence[SentenceSegment],
        target_segment: SentenceSegment,
        rule_summary: Mapping[str, Any],
    ) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
        repetitions = _longest_substring_repetitions(chars, segments, max_ngram_size=self.max_ngram_size)
        targets = _targets_for_segment(repetitions, segments, target_segment, self.repeat_kind, rule_summary)
        return targets, repetitions


def _resolve_target_sentence(segments: Sequence[SentenceSegment], target_sentence: str) -> Dict[str, Any]:
    normalized_target = normalized_cjk(target_sentence)
    if not normalized_target:
        return {
            "segment": None,
            "issue": {
                "type": "missing_target_sentence",
                "message": "metadata.target_sentence must contain at least one CJK character.",
            },
        }
    matches = [segment for segment in segments if normalized_cjk(segment.text) == normalized_target]
    if not matches:
        return {
            "segment": None,
            "issue": {
                "type": "target_sentence_not_found",
                "message": "The target sentence was not found as a rule-derived sentence in the full text.",
                "expected": target_sentence,
            },
        }
    if len(matches) > 1:
        return {
            "segment": None,
            "issue": {
                "type": "ambiguous_target_sentence",
                "message": "The target sentence appears more than once; choose a unique sentence before repair.",
                "actual": target_sentence,
                "matches": [
                    {"sentence_index_1based": segment.sentence_index, "text": segment.text}
                    for segment in matches
                ],
            },
        }
    return {"segment": matches[0], "issue": None}


def _longest_substring_repetitions(
    chars: Sequence[CharInfo],
    segments: Sequence[SentenceSegment],
    max_ngram_size: int,
) -> List[Dict[str, Any]]:
    locator = RepeatRepairTool(max_repetitions=100)
    raw_groups = locator._locate_repetitions(chars, 2, max_ngram_size, 2)
    selected: List[Dict[str, Any]] = []
    covered_ranges: List[Tuple[int, int]] = []
    group_index = 1
    for substring, starts in raw_groups:
        ngram_size = len(substring)
        ranges = [(start, start + ngram_size) for start in starts]
        if ranges and all(any(start >= left and end <= right for left, right in covered_ranges) for start, end in ranges):
            continue
        repetition = locator._build_repetition(group_index, substring, starts, chars, segments, ngram_size)
        selected.append(repetition)
        covered_ranges.extend(ranges)
        group_index += 1
    return selected


def _covered_char_positions(repetitions: Sequence[Mapping[str, Any]]) -> set:
    covered = set()
    for repetition in repetitions:
        for occurrence in repetition.get("occurrences") or []:
            start = _positive_int(occurrence.get("char_start_1based"), 0) - 1
            end = _positive_int(occurrence.get("char_end_1based"), 0)
            if start >= 0 and end >= start:
                covered.update(range(start, end))
    return covered


def _targets_for_segment(
    repetitions: Sequence[Mapping[str, Any]],
    segments: Sequence[SentenceSegment],
    target_segment: SentenceSegment,
    repeat_kind: str,
    rule_summary: Mapping[str, Any],
) -> List[Dict[str, Any]]:
    targets: List[Dict[str, Any]] = []
    segment_map = {segment.sentence_index: segment for segment in segments}
    for repetition in repetitions:
        target_occurrences = [
            occurrence
            for occurrence in repetition.get("occurrences") or []
            if occurrence.get("sentence_index") == target_segment.sentence_index
        ]
        if not target_occurrences:
            continue
        distances = _sentence_distances(repetition, target_segment.sentence_index)
        target = {
            "unit": repetition["substring"],
            "repeat_kind": repeat_kind,
            "ngram_size": repetition["ngram_size"],
            "occurrence_count": repetition["occurrence_count"],
            "occurrences": [
                _api_occurrence(occurrence, repetition["ngram_size"], segment_map)
                for occurrence in repetition.get("occurrences") or []
            ],
            "target_occurrences": [
                _api_occurrence(occurrence, repetition["ngram_size"], segment_map)
                for occurrence in target_occurrences
            ],
            "source_sentence_indices_1based": sorted(
                {
                    int(occurrence["sentence_index"])
                    for occurrence in repetition.get("occurrences") or []
                    if occurrence.get("sentence_index") is not None
                }
            ),
            "min_sentence_distance": min(distances) if distances else 0,
            "rule_window": _sentence_rule_window(target_segment, rule_summary),
        }
        targets.append(target)
    return targets


def _api_occurrence(
    occurrence: Mapping[str, Any],
    ngram_size: int,
    segment_map: Mapping[int, SentenceSegment],
) -> Dict[str, Any]:
    char_start = _positive_int(occurrence.get("char_start_1based"), 0)
    sentence_index = occurrence.get("sentence_index")
    sentence_text = str(occurrence.get("sentence_text") or "")
    sentence_start = _char_position_in_sentence(occurrence, ngram_size)
    if isinstance(sentence_index, int) and sentence_index in segment_map:
        sentence_start = char_start - segment_map[sentence_index].cjk_start_1based + 1
    char_range = [sentence_start, sentence_start + ngram_size - 1]
    return {
        "occurrence_id": occurrence.get("occurrence_id"),
        "sentence_index_1based": sentence_index,
        "sentence_text": sentence_text,
        "char_range_in_sentence_1based": char_range,
        "global_char_range_1based": [char_start, char_start + ngram_size - 1],
        "span": occurrence.get("span"),
    }


def _char_position_in_sentence(occurrence: Mapping[str, Any], ngram_size: int) -> int:
    span = occurrence.get("span") if isinstance(occurrence.get("span"), Mapping) else {}
    sentence_text = str(occurrence.get("sentence_text") or "")
    text = str(span.get("text") or "")
    if text and sentence_text:
        index = sentence_text.find(text)
        if index >= 0:
            return count_cjk(sentence_text[:index]) + 1
    return 1


def _sentence_distances(repetition: Mapping[str, Any], target_sentence_index: int) -> List[int]:
    target_count = sum(
        1 for occurrence in repetition.get("occurrences") or [] if occurrence.get("sentence_index") == target_sentence_index
    )
    distances = [0] if target_count > 1 else []
    for occurrence in repetition.get("occurrences") or []:
        sentence_index = occurrence.get("sentence_index")
        if isinstance(sentence_index, int) and sentence_index != target_sentence_index:
            distances.append(abs(target_sentence_index - sentence_index))
    return distances


def _sentence_rule_window(segment: SentenceSegment, rule_summary: Mapping[str, Any]) -> Dict[str, Any]:
    tone_pattern = list(rule_summary.get("tone_pattern") or [])
    rhyme_positions = set(rule_summary.get("rhyme_positions_1based") or [])
    caesura_positions = set(rule_summary.get("caesura_1based") or [])
    start = segment.cjk_start_1based
    end = segment.cjk_end_1based
    return {
        "sentence_index_1based": segment.sentence_index,
        "sentence_text": segment.text,
        "sentence_char_count": end - start + 1,
        "sentence_char_range_1based": [start, end],
        "tone_pattern": tone_pattern[start - 1 : end] if tone_pattern else [],
        "is_rhyme_sentence": any(position in rhyme_positions for position in range(start, end + 1)),
        "rhyme_positions_in_sentence_1based": [
            position - start + 1 for position in sorted(rhyme_positions) if start <= position <= end
        ],
        "caesura_in_sentence_1based": [
            position - start + 1 for position in sorted(caesura_positions) if start <= position <= end
        ],
    }


def _local_context(segments: Sequence[SentenceSegment], target_segment: SentenceSegment) -> Dict[str, Any]:
    index = target_segment.sentence_index - 1
    prev_segment = segments[index - 1] if index - 1 >= 0 else None
    next_segment = segments[index + 1] if index + 1 < len(segments) else None
    return {
        "prev_sentence": prev_segment.text if prev_segment else "",
        "next_sentence": next_segment.text if next_segment else "",
    }


def _target_sentence_metadata(segment: SentenceSegment) -> Dict[str, Any]:
    return {
        "text": segment.text,
        "sentence_index_1based": segment.sentence_index,
        "span": {"start": segment.start, "end": segment.end, "text": segment.text},
        "char_range_1based": [segment.cjk_start_1based, segment.cjk_end_1based],
    }


def _local_repeat_fit(payload: Mapping[str, Any], max_candidates: int) -> Dict[str, Any]:
    targets = list(payload.get("repeat_targets") or [])
    if not targets:
        return {"action": "allow", "reason_code": "no_repeat_target", "candidates": [], "backend": "local_deterministic_fit"}
    candidates: List[Dict[str, Any]] = []
    target_sentence = str(payload.get("target_sentence") or "")
    for target in targets:
        unit = str(target.get("unit") or "")
        for replacement in _replacement_pool(unit, "local_expression"):
            if count_cjk(replacement) != count_cjk(unit) or replacement == unit:
                continue
            index = target_sentence.rfind(unit)
            if index < 0:
                continue
            candidates.append(
                {
                    "sentence": target_sentence[:index] + replacement + target_sentence[index + len(unit) :],
                    "risk": "medium",
                }
            )
            if len(candidates) >= max_candidates:
                break
        if len(candidates) >= max_candidates:
            break
    return {
        "action": "repair" if candidates else "allow",
        "reason_code": "local_repeat_candidate",
        "candidates": candidates,
        "backend": "local_deterministic_fit",
    }


def _candidate_sentences(raw_candidates: Any, max_candidates: int) -> List[Dict[str, Any]]:
    if not isinstance(raw_candidates, list):
        return []
    candidates: List[Dict[str, Any]] = []
    for raw in raw_candidates[:max_candidates]:
        if isinstance(raw, str):
            sentence = raw.strip()
            risk = None
        elif isinstance(raw, Mapping):
            sentence = str(raw.get("sentence") or raw.get("text") or "").strip()
            risk = raw.get("risk")
        else:
            continue
        if sentence:
            candidates.append({"sentence": sentence, "risk": risk})
    return candidates


def _optional_passed(response: Optional[ToolResponse]) -> bool:
    return response is None or response.passed


def _response_passed(response: Optional[ToolResponse]) -> Optional[bool]:
    return None if response is None else response.passed


def _segments_from_rule_counts(text: str, chars: Sequence[CharInfo], counts: Sequence[Any]) -> List[SentenceSegment]:
    segments: List[SentenceSegment] = []
    start = 0
    for index, raw_count in enumerate(counts, start=1):
        count = _positive_int(raw_count, 0)
        end = min(start + count, len(chars))
        if end <= start:
            continue
        first = chars[start]
        last = chars[end - 1]
        segments.append(
            SentenceSegment(
                sentence_index=index,
                start=first.index,
                end=last.index + 1,
                text=text[first.index : last.index + 1],
                cjk_start_1based=start + 1,
                cjk_end_1based=end,
            )
        )
        start = end
    return segments


def _segments_from_punctuation(text: str, chars: Sequence[CharInfo]) -> List[SentenceSegment]:
    if not chars:
        return []
    break_chars = set("，。！？；、,.!?;\n")
    ranges: List[Tuple[int, int]] = []
    start = 0
    for index, char in enumerate(text):
        if char in break_chars:
            ranges.append((start, index))
            start = index + 1
    if start < len(text):
        ranges.append((start, len(text)))

    segments: List[SentenceSegment] = []
    consumed = 0
    for start_index, end_index in ranges:
        seg_chars = [info for info in chars if start_index <= info.index < end_index]
        if not seg_chars:
            continue
        first = seg_chars[0]
        last = seg_chars[-1]
        consumed += len(seg_chars)
        segments.append(
            SentenceSegment(
                sentence_index=len(segments) + 1,
                start=first.index,
                end=last.index + 1,
                text=text[first.index : last.index + 1],
                cjk_start_1based=consumed - len(seg_chars) + 1,
                cjk_end_1based=consumed,
            )
        )
    return segments


def _segment_for_char(segments: Sequence[SentenceSegment], char_start_1based: int) -> Optional[SentenceSegment]:
    for segment in segments:
        if segment.cjk_start_1based <= char_start_1based <= segment.cjk_end_1based:
            return segment
    return segments[-1] if segments else None


def _repair_window(
    occurrence: Mapping[str, Any],
    ngram_size: int,
    rule_summary: Optional[Mapping[str, Any]],
    repeated_unit: str,
) -> Dict[str, Any]:
    char_start = int(occurrence["char_start_1based"])
    char_end = int(occurrence["char_end_1based"])
    sentence_counts = list(rule_summary.get("sentence_char_counts") or []) if rule_summary else []
    sentence_index = occurrence.get("sentence_index")
    sentence_start = None
    sentence_end = None
    if sentence_counts and isinstance(sentence_index, int) and 1 <= sentence_index <= len(sentence_counts):
        sentence_start = sum(int(item) for item in sentence_counts[: sentence_index - 1]) + 1
        sentence_end = sentence_start + int(sentence_counts[sentence_index - 1]) - 1

    tone_pattern = list(rule_summary.get("tone_pattern") or []) if rule_summary else []
    rhyme_positions = set(rule_summary.get("rhyme_positions_1based") or []) if rule_summary else set()
    return {
        "span": occurrence["span"],
        "char_range_1based": [char_start, char_end],
        "char_count": ngram_size,
        "sentence_index": sentence_index,
        "sentence_text": occurrence.get("sentence_text", ""),
        "sentence_char_range_1based": [sentence_start, sentence_end] if sentence_start and sentence_end else None,
        "tone_pattern": tone_pattern[char_start - 1 : char_end] if tone_pattern else [],
        "rhyme_required": any(position in rhyme_positions for position in range(char_start, char_end + 1)),
        "forbidden_units": [repeated_unit],
    }


def _semantic_label(substring: str, sentence: str) -> Dict[str, str]:
    if any(char in substring for char in "风月花雪云烟霞"):
        return {
            "role": "scene_imagery",
            "meaning": "自然景物意象，通常承担起景、转景或情绪映照功能。",
        }
    if any(char in substring for char in "江水潮波舟帆"):
        return {
            "role": "water_travel_imagery",
            "meaning": "水路或行旅意象，通常承担空间移动、离别或望远功能。",
        }
    if sentence:
        return {"role": "local_expression", "meaning": "局部表达复现，需要结合所在句意替换。"}
    return {"role": "unknown", "meaning": "未能从本地启发式判断表达含义。"}


def _replacement_pool(substring: str, semantic_role: str) -> List[str]:
    exact = {
        "风月": ["烟水", "云影", "江月", "清霜", "花雨"],
        "明月": ["清影", "寒辉", "疏星", "秋声"],
        "江水": ["烟波", "潮声", "浦云", "沙痕"],
        "花影": ["香雾", "疏枝", "红雨", "春痕"],
        "风": ["云", "烟", "雨", "花", "霜", "灯"],
        "月": ["雨", "霜", "灯", "云", "烟", "花"],
        "花": ["月", "云", "烟", "柳", "灯", "霜"],
        "雨": ["月", "云", "烟", "霜", "灯", "花"],
        "云": ["风", "月", "烟", "霜", "灯", "花"],
        "烟": ["云", "水", "月", "霜", "灯", "花"],
    }
    if substring in exact:
        return exact[substring]
    if semantic_role == "water_travel_imagery":
        return ["烟波", "潮声", "浦云", "沙痕", "兰舟"]
    if semantic_role == "scene_imagery":
        return ["烟水", "云影", "清霜", "疏星", "花雨"]
    length = len(substring)
    generic = ["幽思", "新声", "余情", "清景", "微吟"]
    return [item for item in generic if len(item) == length]


def _semantic_preservation_score(source: str, replacement: str) -> float:
    shared = len(set(source).intersection(replacement))
    if shared:
        return 0.65 + min(0.2, shared * 0.05)
    return 0.6


def _prosody_compatibility(validation: Mapping[str, Any]) -> float:
    score = 0.7
    if validation.get("judou_passed") is False:
        score -= 0.2
    if validation.get("prosody_passed") is False:
        score -= 0.2
    if validation.get("repetition_passed"):
        score += 0.1
    return max(0.0, min(1.0, score))


def _form_char_count(rule_summary: Optional[Mapping[str, Any]], text_char_count: int) -> int:
    if rule_summary:
        parsed = _positive_int(rule_summary.get("char_count"), 0)
        if parsed:
            return parsed
    return text_char_count


def _single_char_for_form(metadata: Mapping[str, Any], form_char_count: int) -> bool:
    if not _bool(metadata.get("auto_repetition_by_form_length"), False):
        return False
    threshold = _positive_int(metadata.get("single_char_repetition_max_chars"), 60)
    return form_char_count <= threshold


def _bool(value: Any, default: bool) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized in {"1", "true", "yes", "y", "on"}:
            return True
        if normalized in {"0", "false", "no", "n", "off"}:
            return False
    return default


def _positive_int(value: Any, default: int) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return default
    return parsed if parsed > 0 else default


def _cache_key(text: str, cipai: Optional[str], metadata: Mapping[str, Any]) -> str:
    size = metadata.get("ngram_size") or f"{metadata.get('min_ngram_size', 2)}-{metadata.get('max_ngram_size', 6)}"
    digest = hashlib.sha1(text.encode("utf-8")).hexdigest()[:12]
    return f"{cipai or ''}:{size}:{count_cjk(text)}:{digest}"
