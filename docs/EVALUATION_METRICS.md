# Evaluation Metrics

The evaluation report is a JSON object with:

- `records`: one row per generation.
- `summary`: corpus-level averages and pass rates.

Each record keeps raw tool responses under `records[].tools` for audit and
repair analysis. The summary block contains aggregate metrics only.

## Metrics

### Prosody

- `prosody_pass_rate`: fraction of records whose meter/rhyme validator passes.
  If `check_prosody` is available, evaluation uses it; otherwise it falls back
  to `prosody`.
- `prosody_violation_count`: number of validator issues for one record.
- `out_of_prosody_ratio`: `prosody_violation_count / checked_chars`.
  `checked_chars` comes from tool metrics when available, otherwise expected
  chars, otherwise the generated CJK character count.
- `out_of_prosody_ratio_average`: average of row-level
  `out_of_prosody_ratio`.
- `judou_pass_rate`: fraction of records passing `check_judou`, when that tool
  is available.
- `rhyme_repeat_pass_rate`: fraction of records passing `check_rhyme_repeat`,
  when that tool is available.
- `final_validation_pass_rate`: fraction passing `check_judou`,
  `check_prosody`, and `check_rhyme_repeat` when those tools are available;
  otherwise it follows the available validators.

### Repetition

- `content_repetition_rate`: repeated-unit ratio from the `repetition` tool.
  The current checker searches repeated CJK substrings of length 2 or more.
- `content_repetition_rate_average`: average row-level repetition rate.
- `repeated_substring_count_average`: average number of repeated substring
  issues per record.

### Entity Richness

- `entity_count`: number of extracted entity-like terms.
- `entity_richness`: `entity_count / generated_cjk_char_count`.
- `entity_richness_average`: average row-level entity richness.
- `entity_backend`: extractor source for the row. Defaults to `heuristic`;
  API experiments can use `api_poetic` or `hybrid_api`.
- `entity_items`: structured extracted items with `text`, `category`,
  `evidence`, and `source` when the backend provides them.

### Fluency

- `fluency`: deterministic heuristic fluency score in `[0, 1]`.
- `fluency_passed`: `fluency >= 0.6` by default.
- `fluency_average`: average row-level fluency.
- `fluency_pass_rate`: fraction passing the fluency threshold.
- `fluency_backend`: scorer source for the row. Defaults to `heuristic`; API
  experiments can use `api_judge`.
- `fluency_dimensions`: optional sub-scores such as syntax, semantic
  coherence, classical register, and line connection.
- `fluency_issues`: optional judge-reported local problems.

The heuristic fluency score is only a deterministic placeholder for smoke
tests. The API judge defines `fluency` as a 0-1 score where higher means better
semantic continuity, smoother word choice, stable classical register, and more
natural line-to-line progression.

### Post-Check

- `post_check_passed`: both post-generation checks pass:
  `repetition` and `imagery`.
- `post_check_pass_rate`: average pass rate for that combined condition.
- `repeated_imagery_category_average`: average number of repeated imagery
  categories.

### Tool Calls

Tool-call metrics are extracted from `record.metadata.tool_trace`, the same
shape produced by `ToolCallingRunner`.

- `tool_call_count`: total model-requested tool calls.
- `tool_round_count`: number of rounds with tool observations.
- `unique_tool_count`: number of distinct called tools.
- `per_tool_counts`: calls per tool.
- `failed_tool_response_count`: tool calls whose response had `passed=false`.
- `final_validation_attempt_count`: final local validation calls.
- `final_validation_passed`: pass state of the last final validation bundle.

The summary includes averages for the count metrics plus aggregate
`tool_call_counts`.

## API-Backed Entity And Fluency Metrics

The API path is intended for metric calibration: use a stronger remote model to
fit metric definitions, calibrate thresholds, and create constraints before
moving the same interfaces to a local evaluator service.

Available metric backends:

- `entity.backend = "heuristic"`: deterministic local fallback.
- `entity.backend = "api_poetic"`: API-only poetry-aware entity extraction.
- `entity.backend = "hybrid_api"`: union of local heuristic terms and API
  poetry-aware entities. This is the recommended API calibration setting.
- `fluency.backend = "heuristic"`: deterministic local fallback.
- `fluency.backend = "api_judge"`: API JSON judge for fluency.

Example config:

```json
{
  "api": {
    "model_config": "configs/model.tool_fitting.openai_compatible.local.json",
    "temperature": 0,
    "max_tokens": 1200,
    "timeout": 120
  },
  "cache_path": ".longci_cache/eval_metrics.json",
  "entity": {
    "backend": "hybrid_api",
    "metric_version": "entity.api_poetic.v1"
  },
  "fluency": {
    "backend": "api_judge",
    "metric_version": "fluency.api_judge.v1",
    "threshold": 0.6
  }
}
```

Create the local tool-fitting model config before using API-backed metrics:

```bash
cp configs/model.tool_fitting.openai_compatible.example.json configs/model.tool_fitting.openai_compatible.local.json
```

Run through the full evaluator:

```bash
longci-bench eval \
  --input examples/generations.example.jsonl \
  --specs configs/cipai_specs.example.json \
  --metric-config configs/evaluation.metrics.api.example.json
```

For a quick smoke test with an existing tool-fitting model config, omit
`--metric-config` and pass the model config directly:

```bash
longci-bench eval \
  --input examples/generations.example.jsonl \
  --specs configs/cipai_specs.example.json \
  --metric-model-config configs/model.tool_fitting.openai_compatible.local.json
```

The second form enables `hybrid_api` entity extraction and `api_judge` fluency
with deterministic API defaults. It is useful for checking that the API loop is
healthy, while the explicit metric config is better for reproducible
experiments because it pins cache path, metric versions, and thresholds.
