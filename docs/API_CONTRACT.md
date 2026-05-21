# Tool API Contract

## Tool Request

All tools accept JSON with the same top-level shape:

```json
{
  "tool_name": "prosody",
  "text": "风月无边。\n风月又来。",
  "cipai": "sample_long_ci",
  "metadata": {
    "generation_id": "ex-1"
  }
}
```

`cipai` is required by prosody validation and optional for other tools.

## Tool Response

All tools return JSON with:

```json
{
  "tool_name": "prosody",
  "passed": false,
  "issues": [
    {
      "type": "line_length",
      "span": {"start": 0, "end": 4, "line": 1, "column": 1, "text": "风月无边"},
      "expected": "4 characters",
      "actual": "4 characters",
      "message": "Line length matches example spec."
    }
  ],
  "metrics": {
    "violation_count": 0,
    "checked_lines": 2
  },
  "metadata": {}
}
```

`issues` should always contain machine-readable positions. For repeated terms, `span` points to each occurrence and the issue includes the repeated string or imagery category.

## Callable Tool Contract

Every in-process tool exposes the same callable surface:

```python
response = tool.call({"text": "风月无边。", "cipai": "卜算子"})
```

`tool.call(...)` accepts JSON-compatible input arguments and returns a
JSON-compatible `Tool Response` dict. `ToolRegistry` exposes the same surface at
the registry level:

```python
response = registry.call("check_judou", {"text": "风月，风雨。", "cipai": "卜算子"})
responses = registry.call_many([
  {"tool_name": "get_rule", "text": "卜算子"},
  {"name": "check_judou", "arguments": {"text": "风月，风雨。", "cipai": "卜算子"}}
])
```

The second `call_many` item intentionally accepts the model `tool_call` shape:
`name` plus `arguments`. This keeps the bottom tool layer usable by scripts,
HTTP serving, and model orchestration without each layer writing its own
adapter.

Callable input/output contracts can be exported from the CLI:

```bash
PYTHONPATH=src python3 -m longci_bench.cli tool-contract \
  --poetics-data-dir data/fangcun/config
```

The output contains one item per tool with `name`, `description`,
`tool_group`, `usage_stage`, `model_exposure`, `input_schema`,
`output_schema`, and `model_tool_schema`.

Style tools use the same callable and HTTP contract. Their API-fitted backend
must canonicalize model output into `ToolResponse`; the generation model only
sees the exported schema and structured result, not the hidden fitting prompt.
See `docs/STYLE_TOOLS.md` for the first five style tool protocols and their
required `metadata`/`metrics` objects. CLI registry commands accept
`--style-tool-config`; the FastAPI server reads `LONGCI_STYLE_TOOL_CONFIG`.
The clean style entries are `style_fit` and `style_candidate_rewrite`: callers
may provide only the full text plus `metadata.target_style`, and for rewrites
the exact `metadata.target_sentence`. Rule windows, style vectors, contradiction
spans, prosody constraints, and candidates are derived or validated inside the
tool rather than accepted from callers.

Repair tools also keep the canonical response. For example, `repeat_repair`
returns repeated-substring spans in `issues`, rule-aware repair targets in
`metadata.repair_targets`, and candidate rewrites in `metadata.candidates`.
Language-heavy parts such as expression-meaning analysis or replacement choice
can later be API-fitted, but the visible protocol remains `ToolRequest ->
ToolResponse`.

## HTTP Endpoints

The optional FastAPI app exposes:

- `GET /health`
- `GET /tools`
- `GET /tool-contracts`
- `POST /tool-call`
- `POST /tool-batch`
- `POST /tools/{tool_name}`

The HTTP contract is deliberately the same as the in-process `Tool.run(ToolRequest)` contract.

`POST /tool-call` accepts either a full tool request:

```json
{"tool_name":"check_judou","text":"风月，风雨。","cipai":"卜算子"}
```

or a model-call-shaped payload:

```json
{"name":"check_judou","arguments":{"text":"风月，风雨。","cipai":"卜算子"}}
```

`POST /tool-batch` accepts `{"calls": [...]}` and returns
`{"responses": [...]}`.

## Replacing Placeholder Tools

The repository includes simple local implementations only to keep the release runnable. The intended integration point for the future toolset is `ToolRegistry`.

Two adapters are available:

- `ExternalHTTPTool`: wraps a real tool service that accepts `Tool Request` JSON and returns `Tool Response` JSON.
- `CallableTool`: wraps an in-process Python function with signature `ToolRequest -> ToolResponse`.

External tools can be configured with JSON:

```json
{
  "tools": [
    {
      "name": "prosody",
      "endpoint": "http://127.0.0.1:8001/tools/prosody",
      "description": "Authoritative prosody checker service.",
      "timeout": 30
    }
  ]
}
```

When an external tool uses the same name as a local placeholder, registration overwrites the placeholder. Evaluation and model orchestration keep calling `registry.run(ToolRequest(...))`, so they do not need changes.

## Editable Toolsets

Closed API zero-shot runs can expose a subset or renamed view of the local tools
with `--toolset-config` or `LONGCI_TOOLSET_CONFIG`. The config is JSON:

```json
{
  "include": ["prosody", "rule_lookup", "phrase_suggest"],
  "exclude": ["repetition"],
  "tools": {
    "prosody": {
      "description": "Check a draft ci against cipai meter and rhyme.",
      "metadata_defaults": {
        "genre": "Ci",
        "rhyme_book_name": "Cilinzhengyun"
      }
    }
  }
}
```

Each `tools.<name>` entry can also set `source` to expose an alias over an
existing tool. Descriptions are only model-facing; the underlying tool contract
stays the same.

Toolsets may also define final local validation gates:

```json
{
  "final_validation": {
    "tool_names": ["check_judou", "check_prosody"]
  }
}
```

These tools run against the final model text. All must pass before the runner
accepts the response.

## Local Poetics Data Adapter

Extracted local poetics data can be registered as the `prosody` tool:

```bash
PYTHONPATH=src python3 -m longci_bench.cli tool prosody \
  --poetics-data-dir data/fangcun/config \
  --cipai 卜算子 \
  --text "..."
```

The FastAPI tool server reads the same adapter from environment variables:

```bash
LONGCI_POETICS_DATA_DIR=data/fangcun/config
LONGCI_POETICS_RHYME_BOOK=Cilinzhengyun
LONGCI_POETICS_GENRE=Ci
LONGCI_POETICS_ENSURE_LONGPU=1
```

`ToolRequest.cipai` is passed to the local rule checker as the default
`rule_name`. Per-request overrides can be supplied in `metadata`:

```json
{
  "tool_name": "prosody",
  "text": "generated ci text",
  "cipai": "卜算子",
  "metadata": {
    "genre": "Ci",
    "rhyme_book_name": "Cilinzhengyun",
    "rule_name": "卜算子",
    "ensure_longpu": true
  }
}
```

The response remains the canonical Tool Response. Rule-check details are kept in
`metadata.closest_rule`, `metadata.rhyme_name`, `metadata.rhyme_positions`,
`metadata.rhyme_chars`, `metadata.warnings`, and `metadata.display_segments`.

The extracted data directory is a real runtime dependency, not just a
development convenience. The checker reads JSON files under
`data/fangcun/config` directly and does not import or run any upstream web app.

## Tool Groups

When local poetics data is configured, the registry exposes grouped tools.
See `docs/TOOLS.md` for the full grouping contract.

Base tools for default model use:

- `get_rule`: input `text` is only the cipai/rule name; output includes
  character count, sentence lengths, internal sentence breaks, caesura breaks,
  and rhyme positions. Sentence breaks are derived from explicit `句` comments
  plus rhyme-ending positions.
- `check_judou`: input `text` is only the poem body with punctuation/newlines;
  it checks body character count and judou break positions before meter work.
- `check_prosody`: input `text` is only the same poem body; it checks character
  count, tone, and rhyme after `check_judou` passes.
- `check_rhyme_repeat`: input `text` is only the same poem body; it checks that
  rhyme-foot characters at rule-defined rhyme positions are not duplicated.
  Use it as final validation after `check_prosody`.

Tool descriptions intentionally repeat that titles, cipai labels, prompts,
notes, and explanations must not be included in body-check inputs.

Extra tools:

- `prosody`: broad validation surface that overlaps `check_prosody`.
- `rule_lookup`: broad rule search that overlaps `get_rule`.
- `example_lookup`: network reference lookup for rule candidates and example
  ci works. Use `metadata.mode="rules"` with `text` as only the search term
  when the exact remote rule name is unknown; use `metadata.mode="examples"`
  with `text` or `metadata.rule_name` as only the exact rule name after a rule
  is chosen. The response keeps candidates/examples in `metadata.results`.

Lexical tools:

When `LONGCI_POETICS_DATA_DIR`, `LONGCI_POETICS_PATH`, `--poetics-data-dir`, or
`--poetics-path` is configured, the registry also exposes:

| Tool | `text` | Common `metadata` |
|------|--------|-------------------|
| `char_lookup` | characters to query | `book`, `include_definitions` |
| `rhyme_lookup` | rhyme category name | `book`, `include`, `limit` |
| `rhyme_list` | optional `P`/`Z` tone filter | `book`, `tone`, `limit` |
| `rule_lookup` | rule/cipai search term | `genre`, `char_count`, `limit`, `include_pattern` |
| `phrase_suggest` | anchor character or phrase | `mode`, `length`, `tone`, `limit` |
| `allusion_search` | allusion keyword | `limit` |

Lexical tools all return a normalized `metadata.results` list plus their
older specific keys, such as `metadata.characters`, `metadata.suggestions`, or
`metadata.entries`.

Post-check tools:

- `repetition`: repeated CJK substring spans.
- `imagery`: repeated imagery categories and occurrences.

Repair tools:

- `repeat_repair`: broad deterministic repair surface used for compatibility
  and internal repeat-location helpers.
- `single_char_repeat_repair`: strict API-fitted entry for single-character
  repetition only. Public input is the complete ci body in `text`, the `cipai`,
  and `metadata.target_sentence`; any caller-supplied tone, rhyme, character
  count, rule window, or repair-target metadata fails with
  `illegal_external_constraint`.
- `substring_repeat_repair`: strict API-fitted entry for repeated CJK
  substrings of length 2 or more only, with the same clean public input as
  `single_char_repeat_repair`.

The strict repeat repair tools derive sentence index, sentence distance, tone
slots, rhyme slots, and validation windows internally from `get_rule`. Their
fitted backend receives that internal payload and returns candidate sentences
only. The tool then patches each candidate back into the full text and validates
with local `check_judou`, `check_prosody`, `check_rhyme_repeat`, and repeat
resolution before returning `metadata.validated_candidates`.

Example request for phrase suggestions:

```json
{
  "tool_name": "phrase_suggest",
  "text": "明",
  "metadata": {
    "mode": "head",
    "length": "2",
    "limit": 5
  }
}
```

`mode` for `phrase_suggest` can be `head`, `tail`, `pair`, or `tongwei`. Results are returned in `ToolResponse.metadata` while `passed`, `issues`, and `metrics.result_count` keep the shared tool contract intact.

## Model API Contract

The canonical model response is:

```json
{
  "text": "generated ci text",
  "tool_calls": [
    {
      "name": "prosody",
      "arguments": {"text": "generated ci text", "cipai": "sample_long_ci"}
    }
  ],
  "metadata": {}
}
```

For local model servers, expose an endpoint that returns the same shape.
Evaluation should not special-case local models.

## Zero-Shot API Loop

`longci_bench.cli generate` uses OpenAI-compatible chat completions:

1. Send prompt plus `registry.model_tool_schemas()` as `tools`.
2. Parse assistant `tool_calls`.
3. Execute local tools through `ToolRegistry`.
4. Send each result back as a `tool` role message.
5. Repeat until the model returns final text or `--max-tool-rounds` is reached.

The printed response includes the final text and `metadata.tool_trace` for
analysis.

API credentials can be supplied through `--model-config`:

```json
{
  "provider": "openai-compatible",
  "endpoint": "https://api.example.com/v1/chat/completions",
  "base_url": "",
  "chat_path": "/v1/chat/completions",
  "api_key": "YOUR_API_KEY_HERE",
  "model": "model-name",
  "temperature": 0.7,
  "max_tokens": 4096,
  "timeout": 120
}
```

Command-line model flags override the config; config values override
environment variables.

Use either a full `endpoint` or `base_url` plus `chat_path`. HTTP 404 usually
means the provider's chat-completions path is different from the configured URL.

Keep writing and tool-fitting API configs separate in normal runs:

- `configs/model.writing.openai_compatible.local.json` is for
  `generate` and `generate-suite`.
- `configs/model.tool_fitting.openai_compatible.local.json` is for style-tool
  fitting and API-backed evaluation metrics.
