# LongCi Bench

LongCi Bench is a release-oriented toolkit for evaluating and iterating long ci generation across a 200-cipai benchmark split (`hot100` and `cold100`). It defines one shared contract for local tools, model adapters, zero-shot tool-calling runs, and evaluation reports.

## What This Repository Contains

- Local tool APIs for prosody validation, judou checks, repeated string recall, repeated imagery recall, style tools, and repair helpers.
- Extracted poetics/Fangcun JSON data with in-repo checking logic; the upstream web app is not required at runtime.
- Editable zero-shot toolsets and templates for OpenAI-compatible tool-calling experiments.
- Unified model adapters for API models, local HTTP models, and deterministic smoke tests.
- Evaluation pipeline for prosody pass rate, judou pass rate, final validation pass rate, repetition, entity richness, fluency, and tool-call metrics.
- Config placeholders for replacing the example cipai data with the real `hot100` and `cold100` sets.

## Repository Layout

```text
configs/                 Example cipai splits, model configs, toolsets, and templates
docs/                    Architecture, API contract, release scope, and workflow notes
src/longci_bench/        Core package
  api/                   Optional HTTP tool/model API server
  evaluation/            Metrics and evaluation runner
  models/                Unified model clients and tool-calling loop
  tools/                 Tool implementations and registry
tests/                   Dependency-light unit tests
```

## Quick Start

Create a virtual environment and install the local package:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Run the core tests without installing optional model or API dependencies:

```bash
PYTHONPATH=src python3 -m unittest discover
```

Run one tool locally:

```bash
PYTHONPATH=src python3 -m longci_bench.cli tool prosody \
  --specs configs/cipai_specs.example.json \
  --cipai sample_long_ci \
  --text $'风月无边。\n风月又来。'
```

Export callable input/output contracts:

```bash
PYTHONPATH=src python3 -m longci_bench.cli tool-contract \
  --poetics-data-dir data/fangcun/config
```

Run a tool from one JSON payload:

```bash
PYTHONPATH=src python3 -m longci_bench.cli tool-call \
  --tool-name repetition \
  --input-json '{"text":"风月无边，风月又来。"}'
```

Evaluate JSONL generations:

```bash
PYTHONPATH=src python3 -m longci_bench.cli eval \
  --input examples/generations.example.jsonl \
  --specs configs/cipai_specs.example.json
```

Start the optional tool API server after installing the API extra:

```bash
pip install -e ".[api]"
LONGCI_SPEC_PATH=configs/cipai_specs.example.json uvicorn longci_bench.api.server:create_app --factory
```

Use real tools later by registering external endpoints. Matching tool names override the local placeholders:

```bash
PYTHONPATH=src python3 -m longci_bench.cli eval \
  --input examples/generations.example.jsonl \
  --specs configs/cipai_specs.example.json \
  --tool-config configs/tools.external.example.json
```

Use the extracted local poetics data as the authoritative prosody and reference
toolset. This overrides the placeholder `prosody` tool while keeping the same
`ToolRequest`/`ToolResponse` contract:

```bash
PYTHONPATH=src python3 -m longci_bench.cli tool prosody \
  --poetics-data-dir data/fangcun/config \
  --cipai 卜算子 \
  --text "驿外断桥边，寂寞开无主。已是黄昏独自愁，更著风和雨。无意苦争春，一任群芳妒。零落成泥碾作尘，只有香如故。"
```

When `--poetics-data-dir` is provided, the registry also exposes grouped tools:

- Base tools: `get_rule`, `check_judou`, `check_prosody`, `check_rhyme_repeat`.
- Extra tools: `prosody`, `rule_lookup`, `example_lookup`.
- Lexical tools: `char_lookup`, `rhyme_lookup`, `rhyme_list`, `phrase_suggest`, `allusion_search`.
- Post-check tools: `repetition`, `imagery`.

The lexical tools are:

- `char_lookup`: character tone, rhyme category, and optional definitions.
- `rhyme_lookup`: characters in a rhyme category, with optional neighbor categories.
- `rhyme_list`: rhyme category summaries for a rhyme book.
- `rule_lookup`: search shi/ci rules and cipai variants.
- `phrase_suggest`: phrase head/tail, paired-term, and same-position suggestions.
- `allusion_search`: allusion lookup.

Tool-specific options go through `--metadata-json`:

```bash
PYTHONPATH=src python3 -m longci_bench.cli tool phrase_suggest \
  --poetics-data-dir data/fangcun/config \
  --text 明 \
  --metadata-json '{"mode":"head","length":"2","limit":5}'

PYTHONPATH=src python3 -m longci_bench.cli tool allusion_search \
  --poetics-data-dir data/fangcun/config \
  --text 月 \
  --metadata-json '{"limit":3}'
```

For the HTTP tool API:

```bash
pip install -e ".[api]"
LONGCI_POETICS_DATA_DIR=data/fangcun/config uvicorn longci_bench.api.server:create_app --factory
```

The extracted local poetics data is required at runtime. It includes:

- `data/fangcun/config/ci_rules.json`: ci patterns, about 18 MB.
- `data/fangcun/config/shi_rules.json`: regulated-shi patterns.
- `data/fangcun/config/rhyme_books.json`: rhyme categories.
- `data/fangcun/config/char_dict.json`: character tone/rhyme lookup.
- `data/fangcun/config/t2s_map.json`: traditional-to-simplified fallback.
- `data/fangcun/config/phrase_*.json`: phrase suggestions.
- `data/fangcun/config/allusion_*.json`: allusion search.
- `data/fangcun/config/char_definitions.json`: character definitions.

Legacy `--fangcun-*` flags remain available for backward compatibility. New
integrations should prefer `--poetics-data-dir`.

## Zero-Shot API Experiments

Use the `generate` command to validate closed API models with the same local
toolset. Tool selection and model-facing descriptions are editable in JSON:

```bash
PYTHONPATH=src python3 -m longci_bench.cli tool-schema \
  --poetics-data-dir data/fangcun/config \
  --toolset-config configs/zero_shot/toolsets/base.json
```

Run an OpenAI-compatible API:

```bash
cp configs/model.writing.openai_compatible.example.json configs/model.writing.openai_compatible.local.json
# Fill endpoint, api_key, and model in configs/model.writing.openai_compatible.local.json.

longci-bench generate \
  --model-config configs/model.writing.openai_compatible.local.json \
  --poetics-data-dir data/fangcun/config \
  --toolset-config configs/zero_shot/toolsets/base.json \
  --cipai 卜算子 \
  --prompt "以驿外梅花为意，作《卜算子》一阕。"
```

The runner sends standard `tools` schemas, executes returned `tool_calls`
locally, then returns `tool` messages and records a `tool_trace`. See
`docs/ZERO_SHOT.md`. Add `--dry-run` to print the first API request payload
without calling the endpoint.

Writing and tool-fitting API settings are intentionally separate. Use
`configs/model.writing.openai_compatible.local.json` for `generate` and
`generate-suite`; use `configs/model.tool_fitting.openai_compatible.local.json`
for style-tool fitting and API-backed evaluation metrics.

The MVP zero-shot base path exposes four lightweight local-poetics tools:

- `get_rule`: gets cipai structure; its `text` must be only the cipai/rule name.
- `check_judou`: checks body-only character count and sentence/caesura breaks.
- `check_prosody`: checks body-only tones and rhymes after judou passes.
- `check_rhyme_repeat`: checks that final rhyme-foot characters are not repeated.

`free_tool_calling` also exposes `example_lookup`, a network reference tool for
remote rule-name search and example ci lookup. It is deliberately kept out of
the base toolset.

Each of the four zero-shot protocols has a matching `_few_shot` template and
toolset variant. These variants add `example_lookup` before drafting while
keeping the same final validation gates.

Run one prompt across all configured zero-shot templates:

```bash
longci-bench generate-suite \
  --model-config configs/model.writing.openai_compatible.local.json \
  --poetics-data-dir data/fangcun/config \
  --cipai 疏影 \
  --prompt "以南京古城墙为主题，写作一首疏影。"
```

Add `--text-only` to print only labeled final texts for each template.

## Input Data Format

Evaluation expects JSONL records like:

```json
{"id":"ex-1","split":"hot100","cipai":"sample_long_ci","prompt":"以秋夜为题作词","text":"风月无边。\n风月又来。","model":"dummy"}
```

Replace the example config files with the real benchmark assets:

- `configs/cipai_sets.json`: exactly 100 hot cipai and 100 cold cipai.
- `configs/cipai_specs.json`: formal prosody specs used by the checker.
- Optional imagery/entity lexicons for domain-specific recall and richness analysis.
- `configs/tools.external.json`: optional HTTP endpoints for the real toolset.

Entity richness and fluency can stay on deterministic local heuristics, or be
calibrated through an OpenAI-compatible API during the Mac design phase:

```bash
longci-bench eval \
  --input examples/generations.example.jsonl \
  --specs configs/cipai_specs.example.json \
  --metric-model-config configs/model.tool_fitting.openai_compatible.local.json
```

For reproducible experiments, use `configs/evaluation.metrics.api.example.json`
with `--metric-config`; it pins `hybrid_api` entity extraction, `api_judge`
fluency, cache path, metric versions, and thresholds. The same scorer interface
can later move to local evaluator services without changing evaluation records.

## Release Boundary

This release includes the zero-shot tool-calling surface, local poetics tools,
evaluation metrics, and optional HTTP serving. RL/training code is intentionally
not part of the published surface yet.

- Evaluation only calls model clients through `ModelClient` and tools through `ToolRegistry`.
- Local or served models should expose the same `ModelResponse` shape as API models.
- Real tools should implement the contract in `docs/API_CONTRACT.md`; evaluation and model orchestration should not depend on tool internals.
- Local poetics integration is loaded from extracted data with `--poetics-data-dir` or `LONGCI_POETICS_DATA_DIR`; the benchmark does not import or run any upstream web UI.

See `docs/ARCHITECTURE.md`, `docs/API_CONTRACT.md`, `docs/ZERO_SHOT.md`, and
`docs/RELEASE_SCOPE.md` for details.
