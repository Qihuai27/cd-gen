# Style Tools

Style tools are language tools whose implementations may be fitted by an API
model, but whose public contract must remain the same tool-layer contract used
everywhere else in the project. The current in-repo implementation is a
dependency-free local heuristic backend; it is intentionally shaped like the
future API-fitted or GPU-local backend.

The important boundary is:

```text
ToolRequest(text, cipai, metadata)
  -> style tool protocol
  -> ToolResponse(passed, issues, metrics, metadata)
```

An API model is only an implementation backend. It must not become an implicit
prompt channel for the generation model. The generation model sees only the
tool schema and the structured `ToolResponse`; it never sees the hidden fitting
prompt used to call the API backend.

## Clean Style Entries

The preferred model-facing API-fitted entries are:

```text
style_fit
style_candidate_rewrite
```

They follow the same clean-input rule as the repeat-repair tools. The caller
does not provide style vectors, contradiction spans, prosody constraints, rule
windows, or candidates.

`style_fit` accepts full text plus `metadata.target_style`, and may also accept
`metadata.target_sentence` when judging one sentence inside the full text. If a
target sentence is supplied, the tool locates it through the local rule-derived
sentence segmentation and sends the fitted backend only the internally built
minimal context.

`style_candidate_rewrite` accepts only the complete ci body in `text`, `cipai`,
`metadata.target_style`, and `metadata.target_sentence`. It derives the target
sentence index, neighboring sentences, character count, tone slots, rhyme slots,
and target style profile internally. The fitted backend returns candidate
sentences only. The tool patches each candidate back into the full text and then
validates local character count, style score/contradictions, `check_judou`,
`check_prosody`, and `check_rhyme_repeat` before returning
`metadata.validated_candidates`.

The older operation tools remain available as compatibility and internal
operation surfaces:

```text
style_vectorize
style_rewrite
imagery_map
syntax_map
style_contradiction_scan
```

## API-Fitted Language Tool

The common implementation shape is `ApiFittedLanguageTool`:

```text
ToolRequest
  -> build hidden fitting prompt from the selected protocol
  -> call OpenAI-compatible or local model API
  -> parse strict JSON
  -> validate required protocol fields
  -> canonicalize into ToolResponse
  -> cache by tool name, schema version, style, and input hash
```

All fitted language tools must preserve these invariants:

- Top-level input remains `text`, `cipai`, and `metadata`.
- Top-level output remains `tool_name`, `passed`, `issues`, `metrics`, and
  `metadata`.
- Main results live in `metadata.results` or one clearly named protocol object.
- Every response records `metadata.operation`, `metadata.schema_version`,
  `metadata.style_id` or `metadata.target_style` when applicable,
  `metadata.backend`, and `metadata.cache_key` when caching is enabled.
- `issues` are machine-readable. If the API returns non-JSON, misses required
  fields, or produces an empty required candidate list, the tool returns
  `passed=false` with a concrete issue rather than free-form prose.

The current calibration backend can be a closed API model. Later backend
services can use local language models, vector models, corpus statistics, or
distilled evaluators. The style tool names and response shape should not change
across that migration.

## Tool Group

The first style tools belong to `style_tool`. They are not base tools.

```text
style_tool
  style_fit                   clean-input style judge
  style_candidate_rewrite     clean-input sentence rewrite
  style_vectorize             analysis/statistics
  style_rewrite               generation operator
  imagery_map                 generation operator
  syntax_map                  generation operator
  style_contradiction_scan    diagnostic/post-check
```

Style tools may be exposed through a dedicated toolset experiment, but they
should not be included in the default base toolset with `get_rule`,
`check_judou`, and `check_prosody`.

## Common Metadata

Style tool requests use these common metadata keys when applicable:

```json
{
  "style_id": "jiang_kui_qingkong",
  "target_style": "jiang_kui_qingkong",
  "style_db": "song_ci_styles",
  "schema_version": "style_vectorize.v1",
  "constraints": {}
}
```

Style tool responses use these common metadata keys:

```json
{
  "operation": "style_vectorize",
  "schema_version": "style_vectorize.v1",
  "style_id": "jiang_kui_qingkong",
  "target_style": "jiang_kui_qingkong",
  "backend": "api_fitted",
  "cache_key": "style_vectorize.v1:..."
}
```

## `style_vectorize`

Purpose: turn a text into a structured style vector and retrieve the closest
known style category. This is both a generation support tool and the foundation
for style-corpus statistics.

Input:

```json
{
  "tool_name": "style_vectorize",
  "text": "词正文或风格样本文本",
  "cipai": "疏影",
  "metadata": {
    "input_mode": "text",
    "style_db": "song_ci_styles"
  }
}
```

Output:

```json
{
  "tool_name": "style_vectorize",
  "passed": true,
  "issues": [],
  "metrics": {
    "vector_dimension_count": 8,
    "top_similarity": 0.87
  },
  "metadata": {
    "operation": "style_vectorize",
    "schema_version": "style_vectorize.v1",
    "backend": "api_fitted",
    "cache_key": "style_vectorize.v1:...",
    "style_vector": {
      "dimensions": {
        "diction_plainness": 0.24,
        "imagery_cold_light": 0.82,
        "syntax_inversion": 0.61,
        "emotional_directness": 0.18
      }
    },
    "nearest_styles": [
      {
        "style_id": "jiang_kui_qingkong",
        "label": "姜夔-清空",
        "similarity": 0.87
      }
    ],
    "analysis": {
      "dominant_features": ["imagery_cold_light", "syntax_inversion"],
      "weak_features": ["emotional_directness"]
    }
  }
}
```

Style database behavior:

- The style text database stores reference texts and their `style_vectorize`
  outputs in the same shape as generated texts.
- Statistics for one style are computed over stored vectors, not over ad-hoc
  prompt summaries.
- Generation-time calls can compare a draft against this database through
  `nearest_styles` and vector dimensions.

Failure semantics:

- Non-text input or empty text returns `passed=false`.
- If no nearest style can be computed, return `passed=false` with
  `issues[0].type = "style_vectorization_failed"`.
- If dimensions are missing, return `passed=false` with
  `issues[0].type = "missing_style_vector_dimensions"`.

## `style_rewrite`

Purpose: rewrite a selected slot under a target style and explicit prosody
constraints. This is a language operator, not a validator.

Input:

```json
{
  "tool_name": "style_rewrite",
  "text": "月光照着江上的船",
  "cipai": "疏影",
  "metadata": {
    "slot": "line_2_phrase",
    "target_style": "jiang_kui_qingkong",
    "prosody_constraints": {
      "char_count": 4,
      "tone_pattern": "ZPZZ",
      "rhyme": "侵部",
      "ban_units": ["照着"]
    }
  }
}
```

Output:

```json
{
  "tool_name": "style_rewrite",
  "passed": true,
  "issues": [],
  "metrics": {
    "candidate_count": 3,
    "top_style_score": 0.84
  },
  "metadata": {
    "operation": "style_rewrite",
    "schema_version": "style_rewrite.v1",
    "target_style": "jiang_kui_qingkong",
    "backend": "api_fitted",
    "cache_key": "style_rewrite.v1:...",
    "candidates": [
      {
        "text": "淡月涵江",
        "slot": "line_2_phrase",
        "style_score": 0.84,
        "semantic_preservation": 0.78,
        "prosody_compatibility": 0.9
      }
    ]
  }
}
```

Failure semantics:

- Missing `metadata.slot` returns `passed=false` with `type = "missing_slot"`.
- Missing `metadata.target_style` returns `passed=false` with
  `type = "missing_target_style"`.
- Empty candidate list returns `passed=false` with
  `type = "empty_rewrite_candidates"`.

## `imagery_map`

Purpose: map a source imagery unit to style-compatible replacement imagery.

Input:

```json
{
  "tool_name": "imagery_map",
  "text": "月光",
  "metadata": {
    "target_style": "jiang_kui_qingkong",
    "semantic_role": "cold_light"
  }
}
```

Output:

```json
{
  "tool_name": "imagery_map",
  "passed": true,
  "issues": [],
  "metrics": {
    "result_count": 3,
    "top_style_score": 0.88
  },
  "metadata": {
    "operation": "imagery_map",
    "schema_version": "imagery_map.v1",
    "target_style": "jiang_kui_qingkong",
    "backend": "api_fitted",
    "cache_key": "imagery_map.v1:...",
    "results": [
      {
        "source_imagery": "月光",
        "target_imagery": "淡月",
        "semantic_role": "cold_light",
        "style_score": 0.88,
        "risk": "low",
        "reason": "keeps light imagery while reducing direct modern phrasing"
      }
    ]
  }
}
```

Failure semantics:

- Empty `text` returns `passed=false` with `type = "missing_source_imagery"`.
- Missing `target_style` returns `passed=false`.
- If replacements conflict with the requested semantic role, return
  `passed=false` with `type = "imagery_role_mismatch"`.

## `syntax_map`

Purpose: map a source sentence into style-compatible syntactic alternatives
while preserving the intended meaning.

Input:

```json
{
  "tool_name": "syntax_map",
  "text": "月光照着江上的船",
  "metadata": {
    "target_style": "jiang_kui_qingkong"
  }
}
```

Output:

```json
{
  "tool_name": "syntax_map",
  "passed": true,
  "issues": [],
  "metrics": {
    "result_count": 2,
    "top_style_score": 0.81
  },
  "metadata": {
    "operation": "syntax_map",
    "schema_version": "syntax_map.v1",
    "target_style": "jiang_kui_qingkong",
    "backend": "api_fitted",
    "cache_key": "syntax_map.v1:...",
    "results": [
      {
        "syntax_pattern": "image-first compressed clause",
        "rewritten_syntax": "淡月涵江，孤舟自远",
        "kept_semantics": ["moonlight", "river", "boat"],
        "style_score": 0.81
      }
    ]
  }
}
```

Failure semantics:

- Empty sentence returns `passed=false` with `type = "missing_sentence"`.
- Empty alternatives return `passed=false` with
  `type = "empty_syntax_candidates"`.
- Alternatives that change the core meaning should be returned only with a low
  `style_score` and an issue of `type = "semantic_drift"`.

## `style_contradiction_scan`

Purpose: find imagery, syntax, register, or expression patterns that conflict
with a target style. This is a diagnostic style tool and can be used after
generation or inside a repair loop.

Input:

```json
{
  "tool_name": "style_contradiction_scan",
  "text": "词正文",
  "cipai": "疏影",
  "metadata": {
    "target_style": "jiang_kui_qingkong"
  }
}
```

Output:

```json
{
  "tool_name": "style_contradiction_scan",
  "passed": false,
  "issues": [
    {
      "type": "style_contradiction",
      "span": {"start": 4, "end": 8, "line": 1, "column": 5, "text": "开心漂亮"},
      "severity": "high",
      "message": "Modern direct expression conflicts with the target style."
    }
  ],
  "metrics": {
    "contradiction_count": 1,
    "max_severity": 3
  },
  "metadata": {
    "operation": "style_contradiction_scan",
    "schema_version": "style_contradiction_scan.v1",
    "target_style": "jiang_kui_qingkong",
    "backend": "api_fitted",
    "cache_key": "style_contradiction_scan.v1:...",
    "contradictions": [
      {
        "type": "register",
        "span": {"start": 4, "end": 8, "line": 1, "column": 5, "text": "开心漂亮"},
        "evidence": "modern direct affect and evaluative adjective",
        "severity": "high",
        "suggested_operation": "style_register_convert"
      }
    ]
  }
}
```

Failure semantics:

- Missing target style returns `passed=false`.
- If no contradiction is found, return `passed=true`, empty `issues`, and
  `metrics.contradiction_count = 0`.
- Spans must point to the original input text when a contradiction is local.

## Configuration Draft

Example path: `configs/style_tools.api.example.json`.

```json
{
  "backend": "api_fitted",
  "model_config": "configs/model.tool_fitting.openai_compatible.local.json",
  "style_db_path": "data/style_db",
  "cache_path": ".longci_cache/style_tools.json",
  "strict_json": true,
  "fallback_on_error": false,
  "tools": {
    "style_fit": {"schema_version": "style_fit.v1"},
    "style_candidate_rewrite": {"schema_version": "style_candidate_rewrite.v1"},
    "style_vectorize": {"schema_version": "style_vectorize.v1"},
    "style_rewrite": {"schema_version": "style_rewrite.v1"},
    "imagery_map": {"schema_version": "imagery_map.v1"},
    "syntax_map": {"schema_version": "syntax_map.v1"},
    "style_contradiction_scan": {"schema_version": "style_contradiction_scan.v1"}
  }
}
```

The current local implementation reads `style_db_path` and schema versions from
this config. The `backend`, `model_config`, `cache_path`, `strict_json`, and
`fallback_on_error` fields document the API-fitted backend shape and are
reserved for the fitted implementation. `model_config` should point to the
tool-fitting API config, not the writing model config:

```bash
cp configs/model.tool_fitting.openai_compatible.example.json configs/model.tool_fitting.openai_compatible.local.json
```

Use the config with CLI commands that build a tool registry:

```bash
PYTHONPATH=src python3 -m longci_bench.cli tool style_vectorize \
  --style-tool-config configs/style_tools.api.example.json \
  --text "淡月涵江，短笛在远。"
```

## Acceptance Criteria

- `tool-contract` exports clean and compatibility tools with
  `tool_group = "style_tool"`.
- Every tool returns JSON-compatible `ToolResponse`.
- API non-JSON, missing fields, and empty required candidate lists become
  explicit `issues`.
- `style_vectorize` can process both reference style database texts and
  generated texts into the same vector shape.
