# Release Scope

This release focuses on the runnable zero-shot and evaluation surface:

- local tool execution through `tool`, `tool-call`, `tool-batch`, and
  `tool-contract`;
- extracted poetics/Fangcun data adapters, including `get_rule`,
  `check_judou`, `check_prosody`, and `check_rhyme_repeat`;
- OpenAI-compatible zero-shot generation through `generate` and
  `generate-suite`;
- JSONL evaluation through `eval`;
- batch generation-to-evaluation smoke tests through
  `scripts/run_suite_eval.py`;
- optional FastAPI serving for the same tool contract.

The RL/training track is intentionally excluded from this release. Future
training work should return as a separately reviewed module after the
zero-shot tool contracts, final validation gates, and evaluation reports are
stable.
