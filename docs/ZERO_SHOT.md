# Zero-Shot Tool Experiments

This workflow is the first-class path for closed API validation in the current
release. It lets experiments change the model-facing toolset through JSON,
export tool schemas, and run an OpenAI-compatible tool-call loop from the CLI.

## 1. Configure Tools

Start from:

```bash
configs/zero_shot/toolsets/base.json
```

The config supports:

- `include`: exposed tool names, in model-facing order.
- `exclude`: tool names to hide.
- `tools.<name>.source`: optional source tool when exposing an alias.
- `tools.<name>.description`: model-facing description override.
- `tools.<name>.metadata_defaults`: default metadata merged into every call.

Example alias:

```json
{
  "include": ["meter_check"],
  "tools": {
    "meter_check": {
      "source": "prosody",
      "description": "Check a draft ci against the requested cipai meter.",
      "metadata_defaults": {"genre": "Ci", "rhyme_book_name": "Cilinzhengyun"}
    }
  }
}
```

## 2. Export Tool Schemas

```bash
PYTHONPATH=src python3 -m longci_bench.cli tool-schema \
  --poetics-data-dir data/fangcun/config \
  --toolset-config configs/zero_shot/toolsets/base.json
```

The output is OpenAI-compatible `tools` JSON and can be inspected before a run.

## 3. Base Tool MVP

The current MVP keeps the full local poetics tools in the registry but exposes four
lightweight base tools to models:

- `get_rule`: returns `char_count`, `sentence_char_counts`,
  `internal_sentence_breaks_1based`, `caesura_1based`, and
  `rhyme_positions_1based`. Sentence breaks are derived from both explicit
  `句` comments and rhyme-ending positions. Its `text` input must be only the
  cipai/rule name.
- `check_judou`: checks body-only CJK character count plus sentence and caesura
  break positions. Its `text` input must be only the poem body with
  punctuation/newlines, never the title, cipai name, prompt, or explanation.
- `check_prosody`: checks body-only character count, tones, and rhymes after
  `check_judou` passes.
- `check_rhyme_repeat`: checks body-only final text for duplicated rhyme-foot
  characters. If it fails, revise the repeated rhyme feet, then re-run
  `check_judou`, `check_prosody`, and `check_rhyme_repeat`.

Visible toolset configs live under:

```bash
configs/zero_shot/toolsets/
```

The main grouped configs are:

- `base.json`: default base tools.
- `base_few_shot.json`: base tools plus `example_lookup`; the paired template
  requires remote examples before drafting.
- `base_repair.json`: base validation plus clean-input repeat repair; it exposes
  `single_char_repeat_repair` and `substring_repeat_repair`, not the older broad
  repeat surface.
- `base_repair_few_shot.json`: base repair plus required remote examples before
  drafting.
- `base_style_repair.json`: base repair plus clean-input style judging and
  one-sentence style rewrite through `style_fit` and
  `style_candidate_rewrite`.
- `base_style_repair_few_shot.json`: base style repair plus required remote
  examples before drafting.
- `free_tool_calling.json`: clean free-choice tool surface with base validators,
  clean repeat/style repair, lexical reference tools, and post-check diagnostics.
- `free_tool_calling_few_shot.json`: free-choice surface with an explicit
  `example_lookup` step before drafting.

The strict default is:

```bash
configs/zero_shot/toolsets/base.json
```

It applies final local validation with `check_judou`, `check_prosody`, and
`check_rhyme_repeat` before accepting a final response.

## 4. Run Zero-Shot Generation

Copy the writing model config template and fill in your closed API settings:

```bash
cp configs/model.writing.openai_compatible.example.json configs/model.writing.openai_compatible.local.json
```

`configs/model.*.local.json` is ignored by git. Keep this file for the writing
model used by `generate` and `generate-suite`; tool-fitting and metric backends
should use `configs/model.tool_fitting.openai_compatible.local.json`. The
writing config supports:

- `endpoint`: OpenAI-compatible chat completions URL.
- `base_url` + `chat_path`: alternative to `endpoint` when the provider gives
  a base URL. The default `chat_path` is `/v1/chat/completions`.
- `api_key`: key written directly in the config.
- `api_key_env`: optional environment variable fallback when `api_key` is empty.
- `model`, `temperature`, `max_tokens`, `timeout`.
- `stream`: enable OpenAI-compatible SSE streaming. Live text is written to
  stderr so stdout remains valid final JSON or `--text-only` output.
- `stream_reasoning`: optionally stream provider reasoning chunks to stderr for
  diagnosis. Keep this false for normal runs because it can be very verbose.
- `system_prompt`: model-facing role/policy for the experiment.

If you see `HTTP 404`, the most common cause is an endpoint path mismatch.
Check the provider docs and set either a full `endpoint`, such as
`https://.../v1/chat/completions`, or set `base_url` plus the provider's
chat-completions path.

Run:

```bash
longci-bench generate \
  --model-config configs/model.writing.openai_compatible.local.json \
  --poetics-data-dir data/fangcun/config \
  --toolset-config configs/zero_shot/toolsets/base.json \
  --cipai 卜算子 \
  --prompt "以驿外梅花为意，作《卜算子》一阕。"
```

The CLI sends tool schemas to the model, executes returned `tool_calls` locally,
returns `tool` messages to the API, and prints final text plus `tool_trace`.
The strict base-tool toolset allows wider repair loops, then applies final local
`check_judou`, `check_prosody`, and `check_rhyme_repeat` gates before accepting final text. If the
model stops with text that does not pass, the runner feeds the validation result
back and asks for another revision until the checks pass or the round budget is
exhausted. `check_prosody` uses local poetics Longpu rules by default and returns
every mismatch in `issues` plus a compact `metadata.issue_summary` with 1-based
character position, line, column, offending character, and the expected/actual
message. `check_rhyme_repeat` returns duplicated rhyme-foot positions and
`metadata.repair_targets`; use the existing repair/rewrite tools to change the
later duplicated rhyme feet, then re-run all final checks.

Use `--dry-run` to inspect the first request payload without calling the API:

```bash
longci-bench generate \
  --dry-run \
  --model-config configs/model.writing.openai_compatible.local.json \
  --poetics-data-dir data/fangcun/config \
  --toolset-config configs/zero_shot/toolsets/base.json \
  --cipai 卜算子 \
  --prompt "以驿外梅花为意，作《卜算子》一阕。"
```

Command-line flags override the model config for quick one-off tests:

```bash
longci-bench generate \
  --model-config configs/model.writing.openai_compatible.local.json \
  --temperature 0.3 \
  --max-tokens 2048 \
  --prompt "以秋水为意，作慢词一阕。"
```

For reasoning-heavy models, add `--stream` or set `"stream": true` in the model
config so you can see live output while the request is still running:

```bash
longci-bench generate \
  --stream \
  --model-config configs/model.writing.openai_compatible.local.json \
  --poetics-data-dir data/fangcun/config \
  --toolset-config configs/zero_shot/toolsets/base.json \
  --cipai 疏影 \
  --prompt "以南京古城墙为主题，写作一首疏影。"
```

## 5. Run a Template Suite

Zero-shot templates bind a system prompt, a visible toolset, and runner limits:

```bash
configs/zero_shot/templates/
```

Run the same prompt across every template in that directory:

```bash
longci-bench generate-suite \
  --model-config configs/model.writing.openai_compatible.local.json \
  --poetics-data-dir data/fangcun/config \
  --cipai 疏影 \
  --prompt "以南京古城墙为主题，写作一首疏影。"
```

Use `--dry-run` to inspect every template request without calling the API. Use
`--template path/to/template.json` repeatedly to select a subset.

For a lightweight comparison view, add `--text-only`:

```bash
longci-bench generate-suite \
  --text-only \
  --model-config configs/model.writing.openai_compatible.local.json \
  --poetics-data-dir data/fangcun/config \
  --cipai 疏影 \
  --prompt "以南京古城墙为主题，写作一首疏影。"
```

This prints one labeled text block per template and omits JSON metadata.
