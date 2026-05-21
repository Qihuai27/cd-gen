# Tool Organization

The public tool layer is decoupled from upstream application code. It uses local
poetics rule and lexicon JSON data plus in-repo checking logic. The runtime
surface is always the same JSON-compatible call:

```json
{
  "tool_name": "check_judou",
  "text": "词正文或查询文本",
  "cipai": "疏影",
  "metadata": {}
}
```

Every response keeps the canonical shape:

```json
{
  "tool_name": "check_judou",
  "passed": true,
  "issues": [],
  "metrics": {},
  "metadata": {}
}
```

`tool-contract` exports each tool with `tool_group`, `usage_stage`,
`model_exposure`, input schema, output schema, and model-facing schema:

```bash
PYTHONPATH=src python3 -m longci_bench.cli tool-contract \
  --poetics-data-dir data/fangcun/config
```

## Groups

Ready-to-use toolset config files:

```text
configs/zero_shot/toolsets/base.json
configs/zero_shot/toolsets/base_few_shot.json
configs/zero_shot/toolsets/base_repair.json
configs/zero_shot/toolsets/base_repair_few_shot.json
configs/zero_shot/toolsets/base_style_repair.json
configs/zero_shot/toolsets/base_style_repair_few_shot.json
configs/zero_shot/toolsets/free_tool_calling.json
configs/zero_shot/toolsets/free_tool_calling_few_shot.json
configs/style_tools.api.example.json
```

The zero-shot config layer keeps four base schemes plus matching few-shot
variants:

- `base.json`: rule lookup plus local validation gates.
- `base_few_shot.json`: base validators plus `example_lookup` before drafting.
- `base_repair.json`: base validators plus `single_char_repeat_repair` and
  `substring_repeat_repair`.
- `base_repair_few_shot.json`: base repair with `example_lookup` before
  drafting.
- `base_style_repair.json`: base repair plus `style_fit` and
  `style_candidate_rewrite`.
- `base_style_repair_few_shot.json`: base style repair with `example_lookup`
  before drafting.
- `free_tool_calling.json`: the clean model-facing surface for free tool
  selection, including base validators, clean repeat/style repair, lexical
  reference tools, and post-check diagnostics.
- `free_tool_calling_few_shot.json`: free tool selection with an explicit
  example-lookup requirement before drafting.

### Base Tools

These are the minimal tools intended for default model exposure.

| Tool | Stage | Input rule | Main output |
|------|-------|------------|-------------|
| `get_rule` | pre-draft | `text` is only the cipai/rule name | `metadata.rule` with character count, sentence lengths, caesura, and rhyme positions |
| `check_judou` | draft validation | `text` is only the ci body with punctuation/newlines | judou and character-count issues plus `metadata.issue_summary` |
| `check_prosody` | draft validation | `text` is only the exact ci body after judou is correct | tone/rhyme/character-count issues plus compact repair positions |
| `check_rhyme_repeat` | final validation | `text` is only the exact ci body after meter is correct | repeated rhyme-foot characters plus repair targets |

### Extra Tools

These overlap with or broaden base-tool behavior. Keep them out of default
model exposure unless an experiment explicitly needs them.

| Tool | Why extra |
|------|-----------|
| `prosody` | Full validation surface overlaps `check_prosody`; exposing both can make model tool choice noisier |
| `rule_lookup` | Broad rule search overlaps `get_rule`; useful for exploration, not default drafting |
| `example_lookup` | Network reference tool for example ci works; use only when an experiment wants external examples |

### Lexical Tools

These are character, rhyme, phrase, and allusion reference tools. They all use
`text` as the query, optional constraints in `metadata`, `metrics.result_count`,
and a normalized `metadata.results` list while preserving older specific keys.

| Tool | Query | Common metadata | Specific compatibility key |
|------|-------|-----------------|----------------------------|
| `char_lookup` | one or more characters | `book`, `include_definitions` | `metadata.characters` |
| `rhyme_lookup` | rhyme category name | `book`, `include`, `limit` | `metadata.result` |
| `rhyme_list` | optional `P`/`Z` tone filter | `book`, `tone`, `limit` | `metadata.result` |
| `phrase_suggest` | anchor character or phrase | `mode`, `length`, `tone`, `limit` | `metadata.suggestions` |
| `allusion_search` | allusion keyword | `limit` | `metadata.entries` |

### Example Lookup

`example_lookup` wraps `https://checker.sjtuguoxue.space/api` as a canonical
tool response. It is intentionally not in the base toolset.

- To find remote rule names, call it with `metadata.mode="rules"` and `text`
  as only the cipai/rule search query, for example `水调歌头`. The service
  genre value must be `Ci` or `Shi`; the adapter also accepts `词`/`诗` and
  normalizes them.
- To fetch examples, call it with `metadata.mode="examples"` and `text` or
  `metadata.rule_name` as only the exact rule name, for example
  `水调歌头_龙谱_格一`.
- Output uses `metadata.results` for the model-facing list. In rules mode this
  is compact rule candidates; in examples mode this is example works with
  `title`, `author`, `dynasty`, `type`, `content`, and `content_char_count`.

### Post-Check Tools

These are after-generation diagnostics, not normal drafting tools.

| Tool | Checks |
|------|--------|
| `repetition` | repeated CJK substrings and exact spans |
| `imagery` | repeated imagery terms/categories and occurrences |

### Repair Tools

Repair tools are revision operators: they locate a concrete defect, attach
machine-readable context, and return candidate edits. They are not part of the
base toolset by default.

| Tool | Operation | Main output |
|------|-----------|-------------|
| `repeat_repair` | locate repeated substrings, bind each repair target to sentence and rule windows, and propose replacements | `metadata.repetitions`, `metadata.repair_targets`, `metadata.candidates`, `metadata.best_candidate` |
| `single_char_repeat_repair` | clean-input API-fitted entry for single-character repetition only; derives sentence/rule windows internally from full text plus `metadata.target_sentence` | `metadata.repeat_targets`, `metadata.api_decision`, `metadata.validated_candidates`, `metadata.best_candidate` |
| `substring_repeat_repair` | clean-input API-fitted entry for repeated CJK substrings of length 2 or more only; derives sentence/rule windows internally from full text plus `metadata.target_sentence` | `metadata.repeat_targets`, `metadata.api_decision`, `metadata.validated_candidates`, `metadata.best_candidate` |

`repeat_repair` accepts the ci body in `text`, optional `cipai`, and
`metadata.ngram_size` for exact repeated-substring length. The default search is
2 characters and above; strict short-ci use cases can pass
`metadata.ngram_size: 1` or `metadata.forbid_single_char_repetition: true` to
locate repeated single characters and validate candidates with
`final_check_min_ngram_size: 1`. When local poetics data is configured, it
internally uses `get_rule`, `check_judou`, and `check_prosody` to attach
sentence ranges, tone slots, rhyme requirements, and candidate validation. Its
first backend is deterministic, but the output shape is designed for later
API-fitted semantic interpretation and rewrite services.

`single_char_repeat_repair` and `substring_repeat_repair` are stricter
model-facing repair entries. Their public input is deliberately clean:
`text` is the complete ci body, `cipai` is the requested cipai, and
`metadata` may contain only `target_sentence`. If callers provide tone patterns,
rhyme requirements, character counts, rule windows, repair targets, or other
prosody constraints, the tools return `illegal_external_constraint`. Internally
the tools locate the target sentence, derive sentence distance and prosody
windows from `get_rule`, call the fitted backend with that minimal internal
payload, patch candidate sentences back into the full text, and then validate
with local `check_judou`, `check_prosody`, `check_rhyme_repeat`, and repeat
resolution. Single-character repetition and substring repetition are isolated:
single-character repair ignores characters covered by repeated 2+ character
substrings, while substring repair never reports one-character repeats.

### Style Tools

Style tools are language tools for style vectorization, style-aware rewrite,
imagery mapping, syntax mapping, and contradiction scanning. The current backend
is a dependency-free local heuristic implementation shaped like the future
API-fitted backend. They keep the same `ToolRequest -> ToolResponse` surface,
but their main results are structured language-operation objects instead of
prompt guidance.

The preferred clean API-fitted entries are:

| Tool | Operation | Main output |
|------|-----------|-------------|
| `style_fit` | judge the full text or one internally located target sentence against `metadata.target_style`; derives rule context if `metadata.target_sentence` is supplied | style score, contradictions with spans, nearest styles |
| `style_candidate_rewrite` | rewrite one target sentence toward `metadata.target_style`; derives rule windows internally and validates patched full text | `metadata.validated_candidates`, `metadata.best_candidate` |

Both clean style tools reject caller-supplied style vectors, contradiction
spans, prosody constraints, rule windows, or candidate constraints with
`illegal_external_constraint`. `style_candidate_rewrite` accepts only the
complete ci body in `text`, `cipai`, and `metadata.target_style` plus
`metadata.target_sentence`; candidate sentences are patched back into the full
text before local validation.

These tools are grouped as `style_tool` and are not part of the default base
toolset. See `docs/STYLE_TOOLS.md` for the protocol details and
`configs/style_tools.api.example.json` for the backend/style database config
shape. Its `model_config` should point to
`configs/model.tool_fitting.openai_compatible.local.json`, separate from the
writing model used by `generate`. Registry-building commands accept
`--style-tool-config`.

## Compatibility

New CLI and environment names use `poetics`:

```bash
--poetics-data-dir data/fangcun/config
LONGCI_POETICS_DATA_DIR=data/fangcun/config
```

Legacy `--fangcun-*` and `LONGCI_FANGCUN_*` names remain accepted for existing
scripts, but new docs and configs should use the neutral poetics names.
