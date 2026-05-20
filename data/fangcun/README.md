# Fangcun Extracted Data

This directory contains the useful Fangcun data assets extracted from
`github.com/lyy0323/fangcun`.

Inspected source commit:

```text
4f0b8fc docs: README 全面更新 — 适配开源后架构
```

The LongCi Bench tools use these JSON files directly and do not depend on the
Fangcun web app, Flask server, frontend, Android app, or deployment rewrites.

## Files

- `config/ci_rules.json`: ci meter patterns.
- `config/shi_rules.json`: regulated-shi meter patterns.
- `config/rhyme_books.json`: rhyme books and category relations.
- `config/char_dict.json`: character tone and rhyme membership.
- `config/t2s_map.json`: traditional-to-simplified fallback.
- `config/phrase_head.json`: phrase suggestions by prefix.
- `config/phrase_tail.json`: phrase suggestions by suffix.
- `config/phrase_pairs.json`: paired-term suggestions.
- `config/phrase_tongwei.json`: same-position suggestions.
- `config/allusion_index.json`: allusion search index.
- `config/allusion_entries.json`: allusion entries.
- `config/char_definitions.json`: character definitions.

## License

The upstream Fangcun project is AGPL-3.0. A copy of the upstream license is
stored at `LICENSE.fangcun`. Treat these extracted data assets as Fangcun-derived
material unless a separate license is provided by the data owner.
