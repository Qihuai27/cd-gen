# Documentation

[English README](../README.md) | [简体中文 README](../README.zh-CN.md)

This directory contains the project details that would make the top-level
README too dense. Start with the overview below, then open the specific page for
the workflow you are changing.

## Map

- [Architecture](ARCHITECTURE.md): package layers, data flow, model adapters,
  and the release boundary.
- [Tool organization](TOOLS.md): public tool groups, zero-shot toolsets,
  `example_lookup`, repair tools, and style tools.
- [API contract](API_CONTRACT.md): canonical request/response shape, model
  schemas, HTTP serving, and generation output records.
- [Zero-shot protocols](ZERO_SHOT.md): template matrix, few-shot variants,
  model configuration, and suite execution.
- [Evaluation metrics](EVALUATION_METRICS.md): report structure, validator
  metrics, repetition, entity richness, fluency, and tool-call summaries.
- [Style tools](STYLE_TOOLS.md): style fitting and candidate rewrite protocol.
- [Release scope](RELEASE_SCOPE.md): what belongs to the current public surface
  and what stays outside it.

## Recommended Reading Order

1. Read [Tool organization](TOOLS.md) to understand the callable surface.
2. Read [Zero-shot protocols](ZERO_SHOT.md) before changing templates or
   toolsets.
3. Read [Evaluation metrics](EVALUATION_METRICS.md) before comparing model
   results.
4. Read [API contract](API_CONTRACT.md) when integrating another model or tool
   server.
