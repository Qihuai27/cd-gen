#!/usr/bin/env python3
"""Run zero-shot/few-shot generation suites for a cipai list, then evaluate."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional


DEFAULT_TEMPLATES = [
    "configs/zero_shot/templates/base.json",
    "configs/zero_shot/templates/base_few_shot.json",
    "configs/zero_shot/templates/base_repair.json",
    "configs/zero_shot/templates/base_repair_few_shot.json",
    "configs/zero_shot/templates/base_style_repair.json",
    "configs/zero_shot/templates/base_style_repair_few_shot.json",
    "configs/zero_shot/templates/free_tool_calling.json",
    "configs/zero_shot/templates/free_tool_calling_few_shot.json",
]


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    repo_root = Path(__file__).resolve().parents[1]
    output_dir = Path(args.output_dir).expanduser().resolve()
    suites_dir = output_dir / "suites"
    output_dir.mkdir(parents=True, exist_ok=True)
    suites_dir.mkdir(parents=True, exist_ok=True)

    entries = load_cipai_entries(Path(args.cipai_json).expanduser())
    if args.limit is not None:
        entries = entries[: max(args.limit, 0)]
    if not entries:
        raise SystemExit("No cipai entries found in input JSON.")

    templates = args.template or DEFAULT_TEMPLATES
    generation_records_path = output_dir / "generations.jsonl"
    eval_report_path = output_dir / "eval_report.json"
    manifest_path = output_dir / "manifest.json"
    manifest: Dict[str, Any] = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "cipai_json": str(Path(args.cipai_json).expanduser()),
        "output_dir": str(output_dir),
        "templates": templates,
        "dry_run": bool(args.dry_run),
        "items": [],
    }

    records: List[Dict[str, Any]] = []
    for index, entry in enumerate(entries, start=1):
        cipai = entry["cipai"]
        prompt = args.prompt_template.format(
            cipai=cipai,
            rule_name=entry.get("rule_name") or cipai,
            topic=args.topic,
            index=index,
        )
        suite_output = suites_dir / f"{index:03d}-{safe_slug(cipai)}.json"
        suite_args = build_generate_suite_command(
            args,
            templates=templates,
            cipai=cipai,
            prompt=prompt,
            output_path=suite_output,
        )
        result = run_command(suite_args, cwd=repo_root)
        item_manifest = {
            "index": index,
            "cipai": cipai,
            "rule_name": entry.get("rule_name"),
            "prompt": prompt,
            "suite_output": str(suite_output),
            "returncode": result.returncode,
            "stderr": result.stderr[-4000:],
        }
        if result.returncode != 0:
            manifest["items"].append(item_manifest)
            write_json(manifest_path, manifest)
            raise SystemExit(f"generate-suite failed for {cipai}. See {suite_output} and {manifest_path}.")

        suite_payload = json.loads(suite_output.read_text(encoding="utf-8"))
        item_manifest["template_count"] = suite_payload.get("template_count")
        item_manifest["record_count"] = len(suite_payload.get("results") or [])
        manifest["items"].append(item_manifest)
        if not args.dry_run:
            records.extend(records_from_suite(suite_payload, entry=entry, prompt=prompt, index=index))

    if args.dry_run:
        manifest["generation_records"] = None
        manifest["eval_report"] = None
        write_json(manifest_path, manifest)
        print(f"Dry run complete. Manifest: {manifest_path}")
        return 0

    write_jsonl(generation_records_path, records)
    manifest["generation_records"] = str(generation_records_path)
    manifest["record_count"] = len(records)

    eval_args = build_eval_command(args, generation_records_path=generation_records_path, output_path=eval_report_path)
    eval_result = run_command(eval_args, cwd=repo_root)
    manifest["eval_report"] = str(eval_report_path)
    manifest["eval_returncode"] = eval_result.returncode
    manifest["eval_stderr"] = eval_result.stderr[-4000:]
    write_json(manifest_path, manifest)
    if eval_result.returncode != 0:
        raise SystemExit(f"eval failed. See {manifest_path}.")

    print(f"Generation records: {generation_records_path}")
    print(f"Evaluation report: {eval_report_path}")
    print(f"Manifest: {manifest_path}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run generate-suite across zero-shot/few-shot templates for a cipai JSON list, then evaluate outputs.",
    )
    parser.add_argument("--cipai-json", required=True, help="JSON file containing cipai names or rule-list results.")
    parser.add_argument("--output-dir", required=True, help="Directory for suite outputs, generations.jsonl, eval report, and manifest.")
    parser.add_argument("--model-config", default="configs/model.writing.openai_compatible.local.json")
    parser.add_argument("--metric-config", help="Optional API-backed metric config for eval.")
    parser.add_argument("--metric-model-config", help="Optional quick API metric model config for eval.")
    parser.add_argument("--poetics-data-dir", default="data/fangcun/config")
    parser.add_argument("--imagery", default="configs/imagery_lexicon.example.json")
    parser.add_argument("--specs", help="Optional specs JSON for non-poetics example records.")
    parser.add_argument("--style-tool-config", help="Optional style tool backend config.")
    parser.add_argument("--template", action="append", help="Template path. Repeat to override the default eight templates.")
    parser.add_argument("--topic", default="江南初雪", help="Topic injected into --prompt-template.")
    parser.add_argument(
        "--prompt-template",
        default="以{topic}为题，写一首{cipai}。",
        help="Python format string with {cipai}, {rule_name}, {topic}, and {index}.",
    )
    parser.add_argument("--limit", type=int, help="Only process the first N cipai entries.")
    parser.add_argument("--max-tool-rounds", type=int)
    parser.add_argument("--max-tool-calls-per-tool", type=int)
    parser.add_argument("--max-tokens", type=int)
    parser.add_argument("--timeout", type=float)
    parser.add_argument("--temperature", type=float)
    parser.add_argument("--stream", action="store_true")
    parser.add_argument("--stream-reasoning", action="store_true")
    parser.add_argument("--dry-run", action="store_true", help="Only write generate-suite dry-run payloads; skip generation records and eval.")
    return parser


def load_cipai_entries(path: Path) -> List[Dict[str, Any]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    raw_items: Iterable[Any]
    if isinstance(data, list):
        raw_items = data
    elif isinstance(data, dict):
        for key in ("cipai", "cipais", "rules", "results", "items"):
            if isinstance(data.get(key), list):
                raw_items = data[key]
                break
        else:
            raw_items = [data]
    else:
        raise SystemExit("cipai JSON must be a list or object.")

    entries: List[Dict[str, Any]] = []
    seen = set()
    for item in raw_items:
        entry = normalize_cipai_entry(item)
        if not entry:
            continue
        key = (entry["cipai"], entry.get("rule_name"))
        if key in seen:
            continue
        seen.add(key)
        entries.append(entry)
    return entries


def normalize_cipai_entry(item: Any) -> Optional[Dict[str, Any]]:
    if isinstance(item, str):
        text = item.strip()
        if not text:
            return None
        return {"cipai": cipai_from_rule_name(text), "rule_name": text if "_" in text else None, "raw": item}
    if not isinstance(item, dict):
        return None
    rule_name = first_string(item, "rule_name", "name", "rule")
    cipai = first_string(item, "cipai", "ci", "title")
    if not cipai and rule_name:
        cipai = cipai_from_rule_name(rule_name)
    if not cipai:
        return None
    return {
        "cipai": cipai,
        "rule_name": rule_name if rule_name and rule_name != cipai else None,
        "raw": item,
    }


def first_string(mapping: Dict[str, Any], *keys: str) -> Optional[str]:
    for key in keys:
        value = mapping.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def cipai_from_rule_name(value: str) -> str:
    return value.split("_", 1)[0].strip()


def build_generate_suite_command(
    args: argparse.Namespace,
    templates: List[str],
    cipai: str,
    prompt: str,
    output_path: Path,
) -> List[str]:
    command = [
        sys.executable,
        "-m",
        "longci_bench.cli",
        "generate-suite",
        "--model-config",
        args.model_config,
        "--poetics-data-dir",
        args.poetics_data_dir,
        "--cipai",
        cipai,
        "--prompt",
        prompt,
        "--output",
        str(output_path),
    ]
    for template in templates:
        command.extend(["--template", template])
    if args.dry_run:
        command.append("--dry-run")
    append_optional(command, "--style-tool-config", args.style_tool_config)
    append_optional(command, "--max-tool-rounds", args.max_tool_rounds)
    append_optional(command, "--max-tool-calls-per-tool", args.max_tool_calls_per_tool)
    append_optional(command, "--max-tokens", args.max_tokens)
    append_optional(command, "--timeout", args.timeout)
    append_optional(command, "--temperature", args.temperature)
    if args.stream:
        command.append("--stream")
    if args.stream_reasoning:
        command.append("--stream-reasoning")
    return command


def build_eval_command(args: argparse.Namespace, generation_records_path: Path, output_path: Path) -> List[str]:
    command = [
        sys.executable,
        "-m",
        "longci_bench.cli",
        "eval",
        "--input",
        str(generation_records_path),
        "--poetics-data-dir",
        args.poetics_data_dir,
        "--output",
        str(output_path),
    ]
    append_optional(command, "--specs", args.specs)
    append_optional(command, "--imagery", args.imagery)
    append_optional(command, "--metric-config", args.metric_config)
    append_optional(command, "--metric-model-config", args.metric_model_config)
    append_optional(command, "--style-tool-config", args.style_tool_config)
    return command


def append_optional(command: List[str], flag: str, value: Any) -> None:
    if value is not None:
        command.extend([flag, str(value)])


def records_from_suite(suite_payload: Dict[str, Any], entry: Dict[str, Any], prompt: str, index: int) -> List[Dict[str, Any]]:
    records: List[Dict[str, Any]] = []
    cipai = str(suite_payload.get("cipai") or entry["cipai"])
    for result in suite_payload.get("results") or []:
        template = str(result.get("template") or "template")
        response = result.get("response") or {}
        selected_text, selected_source = select_generated_text(response)
        record_id = f"{index:03d}-{safe_slug(cipai)}-{safe_slug(template)}"
        records.append(
            {
                "id": record_id,
                "split": "suite_eval",
                "cipai": cipai,
                "prompt": prompt,
                "text": selected_text,
                "model": model_name_from_response(response),
                "metadata": {
                    "template": template,
                    "template_description": result.get("description"),
                    "rule_name": entry.get("rule_name"),
                    "source_cipai_entry": entry.get("raw"),
                    "selected_text_source": selected_source,
                    "visible_response_text": str(response.get("text") or ""),
                    "response": response,
                },
            }
        )
    return records


def select_generated_text(response: Dict[str, Any]) -> tuple:
    """Prefer body text that has been passed to local validators."""

    visible = str(response.get("text") or "").strip()
    metadata = response.get("metadata") if isinstance(response.get("metadata"), dict) else {}
    trace = metadata.get("tool_trace") if isinstance(metadata, dict) else []
    priorities = {
        "check_rhyme_repeat": 4,
        "check_prosody": 3,
        "prosody": 3,
        "check_judou": 2,
    }
    best: Optional[tuple] = None
    if isinstance(trace, list):
        for round_index, round_item in enumerate(trace):
            observations = round_item.get("observations") if isinstance(round_item, dict) else []
            if not isinstance(observations, list):
                continue
            for observation_index, observation in enumerate(observations):
                if not isinstance(observation, dict):
                    continue
                call = observation.get("call") if isinstance(observation.get("call"), dict) else {}
                response_payload = observation.get("response") if isinstance(observation.get("response"), dict) else {}
                name = str(call.get("name") or response_payload.get("tool_name") or "")
                arguments = call.get("arguments") if isinstance(call.get("arguments"), dict) else {}
                text = str(arguments.get("text") or "").strip()
                if not text:
                    continue
                priority = priorities.get(name, 1)
                if response_payload.get("passed") is True:
                    priority += 10
                rank = (priority, round_index, observation_index)
                if best is None or rank > best[0]:
                    best = (rank, text, f"tool_trace.{name}")
    if best is not None:
        return best[1], best[2]
    return visible, "response.text"


def model_name_from_response(response: Dict[str, Any]) -> str:
    metadata = response.get("metadata") if isinstance(response, dict) else {}
    raw_model = metadata.get("raw_model") if isinstance(metadata, dict) else None
    return str(raw_model or "generate-suite")


def run_command(command: List[str], cwd: Path) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    src_path = str(cwd / "src")
    env["PYTHONPATH"] = src_path if not env.get("PYTHONPATH") else f"{src_path}{os.pathsep}{env['PYTHONPATH']}"
    return subprocess.run(command, cwd=str(cwd), env=env, text=True, capture_output=True)


def write_json(path: Path, payload: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def write_jsonl(path: Path, rows: Iterable[Dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")))
            handle.write("\n")


def safe_slug(value: str) -> str:
    chars = []
    for char in value:
        if char.isalnum() or char in {"-", "_"}:
            chars.append(char)
        else:
            chars.append("-")
    slug = "".join(chars).strip("-_")
    return slug or "item"


if __name__ == "__main__":
    raise SystemExit(main())
