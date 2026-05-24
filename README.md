# LongCi Bench

**English** | [简体中文](README.zh-CN.md) | [Documentation](docs/README.md)

LongCi Bench is a release-oriented toolkit for long-form Chinese ci generation.
It gives writers and model builders one shared contract for local poetics tools,
OpenAI-compatible tool calling, zero-shot and few-shot prompt suites, and
validator-backed evaluation.

The project is designed for experiments where the generated text must be checked
against cipai structure, judou, tone and rhyme rules, repeated rhyme feet, and
post-generation repetition diagnostics.

## Highlights

- Local poetics tools for rule lookup, judou checks, prosody checks, rhyme-foot
  repetition, lexical references, style tools, and repair helpers.
- A compact zero-shot protocol matrix with matching few-shot variants that can
  fetch example ci through `example_lookup`.
- One OpenAI-compatible tool-calling runner for closed APIs, local HTTP models,
  and deterministic smoke tests.
- JSONL evaluation reports for prosody, judou, final validation, repetition,
  imagery, entity richness, fluency, and tool-call behavior.
- `scripts/run_suite_eval.py` for batch generation and evaluation from cipai
  lists or remote rule-list JSON.

## Quick Start

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Run the dependency-light test suite:

```bash
PYTHONPATH=src python3 -m unittest discover
```

Export the callable tool contracts:

```bash
PYTHONPATH=src python3 -m longci_bench.cli tool-contract \
  --poetics-data-dir data/fangcun/config
```

Run one local tool:

```bash
PYTHONPATH=src python3 -m longci_bench.cli tool get_rule \
  --poetics-data-dir data/fangcun/config \
  --text 水调歌头
```

Evaluate existing JSONL generations:

```bash
PYTHONPATH=src python3 -m longci_bench.cli eval \
  --input examples/generations.example.jsonl \
  --specs configs/cipai_specs.example.json
```

## Generate With Tools

Create a local model config from the example file, then fill in your endpoint,
API key, and model name:

```bash
cp configs/model.writing.openai_compatible.example.json \
  configs/model.writing.openai_compatible.local.json
```

Run one prompt across the configured zero-shot and few-shot templates:

```bash
PYTHONPATH=src python3 -m longci_bench.cli generate-suite \
  --model-config configs/model.writing.openai_compatible.local.json \
  --poetics-data-dir data/fangcun/config \
  --cipai 疏影 \
  --prompt "以南京古城墙为主题，写作一首疏影。"
```

Add `--dry-run` to inspect the first API request without calling the model, or
`--text-only` to print only the final generated texts.

## Batch Suite Evaluation

Use the batch script when you have a cipai list or a remote `rules/list`-style
JSON response and want to check the full generation-to-evaluation path.

```bash
python3 scripts/run_suite_eval.py \
  --cipai-json /path/to/cipai_list.json \
  --output-dir /private/tmp/longci_suite_eval \
  --model-config configs/model.writing.openai_compatible.local.json \
  --poetics-data-dir data/fangcun/config \
  --imagery configs/imagery_lexicon.example.json \
  --limit 2
```

The output directory contains:

- `suites/*.json`: raw `generate-suite` results per cipai.
- `generations.jsonl`: normalized records ready for `longci-bench eval`.
- `eval_report.json`: aggregate metrics and per-record validation details.
- `manifest.json`: selected templates, commands, prompts, and output paths.

For a chain-only smoke test:

```bash
python3 scripts/run_suite_eval.py \
  --cipai-json /path/to/cipai_list.json \
  --output-dir /private/tmp/longci_suite_smoke \
  --limit 2 \
  --dry-run
```

## Tool Surface

When `--poetics-data-dir data/fangcun/config` is configured, the registry exposes
the release tool groups:

- Base validation: `get_rule`, `check_judou`, `check_prosody`,
  `check_rhyme_repeat`.
- Example and lookup: `example_lookup`, `rule_lookup`, `char_lookup`,
  `rhyme_lookup`, `rhyme_list`, `phrase_suggest`, `allusion_search`.
- Post-check: `repetition`, `imagery`.
- Repair and style: `single_char_repeat_repair`, `substring_repeat_repair`,
  `style_fit`, `style_candidate_rewrite`.

See [docs/TOOLS.md](docs/TOOLS.md) and
[docs/API_CONTRACT.md](docs/API_CONTRACT.md) for exact inputs, outputs, and
model-facing schemas.

## Repository Layout

```text
configs/                 Example splits, model configs, toolsets, and templates
data/fangcun/config/     Extracted local poetics data used by the tools
docs/                    Architecture, tool contracts, metrics, and release notes
examples/                Small JSONL examples for evaluation smoke tests
scripts/                 Batch workflows for generation and evaluation
src/longci_bench/        Core package
tests/                   Unit tests
```

## Documentation

- [Documentation index](docs/README.md)
- [Architecture](docs/ARCHITECTURE.md)
- [Tool organization](docs/TOOLS.md)
- [API contract](docs/API_CONTRACT.md)
- [Zero-shot and few-shot protocols](docs/ZERO_SHOT.md)
- [Evaluation metrics](docs/EVALUATION_METRICS.md)
- [Release scope](docs/RELEASE_SCOPE.md)

## Release Boundary

This release includes the zero-shot tool-calling surface, local poetics tools,
evaluation metrics, batch suite evaluation, and optional FastAPI serving. The
RL/training track is intentionally outside the published surface for now.

## License

LongCi Bench is released under the [MIT License](LICENSE).
