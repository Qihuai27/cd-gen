# Architecture

## Goals

LongCi Bench is built around one principle: every actor calls the same tool and
model contracts.

- API models can receive tool schemas and return tool calls.
- Local models can be wrapped behind a local HTTP endpoint or in-process adapter.
- Final evaluation can call API or local models through the same adapter surface.
- Tools can run in-process, through the optional HTTP server, or behind external
  endpoints without changing evaluators.

## Main Components

### Tool Layer

`longci_bench.tools` contains an in-process registry and local tools:

- `prosody`: validates generated text against cipai specs or local poetics data.
- `repetition`: finds repeated substrings and reports repetition metrics.
- `imagery`: finds repeated imagery categories and literal imagery terms.

Every tool is also a JSON-compatible callable unit: `Tool.call(input_dict)` and
`ToolRegistry.call(name, input_dict)` return canonical `ToolResponse` dicts,
while `ToolRegistry.call_many(...)` accepts both direct tool requests and model
`tool_call`-shaped payloads. `Tool.contract()` exports the input schema, output
schema, and model-facing schema for the same implementation. This is the bottom
tool layer boundary used by scripts, HTTP serving, and model orchestration.

The HTTP server in `longci_bench.api.server` exposes the same tools as JSON endpoints.

The local poetics data adapter reads extracted JSON rule and lexicon files
directly, then runs in-repo checking logic. It does not import or run any
upstream application code. When configured, it registers the authoritative
`prosody` tool plus grouped drafting and reference tools.

The same extracted data directory can expose tools through a shared local data client:

- `get_rule`
- `check_judou`
- `check_prosody`
- `check_rhyme_repeat`
- `example_lookup`
- `prosody`
- `rule_lookup`
- `char_lookup`
- `rhyme_lookup`
- `rhyme_list`
- `phrase_suggest`
- `allusion_search`

Tools are grouped in the exported contract:

- `base_tool`: `get_rule`, `check_judou`, `check_prosody`,
  `check_rhyme_repeat`; the lightweight default model-facing tools.
- `extra_tool`: `prosody`, `rule_lookup`, `example_lookup`; useful but
  overlapping, broader, or network-backed compared with the base tools.
- `lexical_tool`: `char_lookup`, `rhyme_lookup`, `rhyme_list`,
  `phrase_suggest`, `allusion_search`; reference tools with normalized
  `metadata.results` output.
- `post_check_tool`: `repetition`, `imagery`; after-generation diagnostics.
- `style_tool`: clean style fitting and candidate rewrite entries, including
  `style_fit` and `style_candidate_rewrite`.
- `repair_tool`: revision tools that locate defects and return candidate edits,
  including `single_char_repeat_repair` and `substring_repeat_repair`.

For zero-shot experiments, `toolset` JSON config can expose a smaller or renamed
view of the registry, override model-facing descriptions, and set default
metadata for individual tools. The underlying tool implementations remain
unchanged.

Zero-shot template JSON files bind a system prompt, visible toolset config, and
runner limits. The `generate-suite` CLI command runs the same prompt across a
set of templates and returns per-template outputs for comparison.

The release template matrix contains four zero-shot protocols and four matching
few-shot variants. The few-shot variants add `example_lookup` before drafting
while keeping the same validation gates.

### Model Layer

`longci_bench.models` defines `ModelClient` and concrete adapters:

- `DummyModelClient`: deterministic tests and smoke runs.
- `HTTPModelClient`: local models or any server that accepts JSON.
- `OpenAICompatibleClient`: OpenAI-compatible chat endpoint for API models.

`ToolCallingRunner` coordinates generation and tool execution without knowing
which model backend is used.

For OpenAI-compatible closed APIs, the runner uses standard chat-completion tool
loops: assistant `tool_calls` are executed locally, then returned as `tool` role
messages. This is the preferred validation path for the release.

### Evaluation Layer

`longci_bench.evaluation` consumes JSONL generations or model outputs, runs
tools, and writes aggregate metrics.

Entity richness and fluency are scorer interfaces, not hard-coded model calls:

- default local backends keep tests and offline smoke runs dependency-free;
- API backends (`hybrid_api` entities and `api_judge` fluency) are enabled only
  through metric config;
- later evaluator services can replace the API backend behind the same
  `EntityExtractor` and `FluencyScorer` contracts.

## Data Flow

```text
Prompt + cipai
  -> ModelClient.generate(...)
  -> optional tool calls through ToolRegistry or HTTP tool API
  -> generated ci
  -> evaluation tools and metrics
  -> JSON summary
```

## Release Boundary

- Shared: schemas, tool registry, model interface, config readers.
- Evaluation-only: benchmark JSONL, metric aggregation, reports.
- Zero-shot-only: model-facing tool schemas, tool-call loop, template suites.
- Excluded for this release: RL/training modules, reward shaping, rollout state,
  checkpoints, trainer logs.
