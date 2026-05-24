# LongCi Bench

[English](README.md) | **简体中文** | [文档索引](docs/README.md)

LongCi Bench 是一个面向长调词生成的工具调用与评测框架。它把词谱查询、句读检查、格律校验、韵脚重复检查、例词参考、修复工具、生成协议和评测报告放在同一套 JSON 兼容接口之下，方便对闭源 API 模型、本地模型和确定性 smoke test 做同口径比较。

这个仓库当前聚焦“可发布、可复现、可验证”的 zero-shot / few-shot 生成链路：模型可以调用本地诗词工具，生成结果再进入同一套校验器和评测报告。

## 亮点

- 本地诗学工具：词谱、句读、格律、韵脚重复、字韵查询、词汇建议、典故查询、风格工具和修复工具。
- 四组 zero-shot 协议，以及一一对应的 few-shot 版本；few-shot 版本会通过 `example_lookup` 获取例词后再写作。
- 统一的 OpenAI-compatible tool-calling runner，可用于闭源 API、本地 HTTP 模型和确定性测试模型。
- JSONL 评测链路：覆盖格律、句读、最终校验、重复、意象、实体丰富度、流畅度和工具调用统计。
- `scripts/run_suite_eval.py` 支持从词牌列表或远端 `rules/list` 风格 JSON 自动生成、转换、评测并保存结果。

## 快速开始

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

运行轻量测试：

```bash
PYTHONPATH=src python3 -m unittest discover
```

导出工具契约：

```bash
PYTHONPATH=src python3 -m longci_bench.cli tool-contract \
  --poetics-data-dir data/fangcun/config
```

调用一个本地工具：

```bash
PYTHONPATH=src python3 -m longci_bench.cli tool get_rule \
  --poetics-data-dir data/fangcun/config \
  --text 水调歌头
```

评测已有生成结果：

```bash
PYTHONPATH=src python3 -m longci_bench.cli eval \
  --input examples/generations.example.jsonl \
  --specs configs/cipai_specs.example.json
```

## 使用工具生成

先复制写作模型配置，并填入 endpoint、api_key 和 model：

```bash
cp configs/model.writing.openai_compatible.example.json \
  configs/model.writing.openai_compatible.local.json
```

让同一个题目跑过所有已配置的 zero-shot / few-shot 模板：

```bash
PYTHONPATH=src python3 -m longci_bench.cli generate-suite \
  --model-config configs/model.writing.openai_compatible.local.json \
  --poetics-data-dir data/fangcun/config \
  --cipai 疏影 \
  --prompt "以南京古城墙为主题，写作一首疏影。"
```

可加 `--dry-run` 查看首个 API 请求而不真正调用模型；可加 `--text-only` 只输出各模板的最终正文。

## 批量生成与评测

当你已经拿到一个词牌列表，或者拿到远端 `rules/list` 风格的 JSON 时，可以用脚本检查完整链路是否打通。

```bash
python3 scripts/run_suite_eval.py \
  --cipai-json /path/to/cipai_list.json \
  --output-dir /private/tmp/longci_suite_eval \
  --model-config configs/model.writing.openai_compatible.local.json \
  --poetics-data-dir data/fangcun/config \
  --imagery configs/imagery_lexicon.example.json \
  --limit 2
```

输出目录会包含：

- `suites/*.json`：每个词牌的原始 `generate-suite` 输出。
- `generations.jsonl`：整理后的评测输入。
- `eval_report.json`：汇总指标与逐条校验详情。
- `manifest.json`：模板、命令、题目和输出路径记录。

只测试链路、不调用写作模型：

```bash
python3 scripts/run_suite_eval.py \
  --cipai-json /path/to/cipai_list.json \
  --output-dir /private/tmp/longci_suite_smoke \
  --limit 2 \
  --dry-run
```

## 工具范围

配置 `--poetics-data-dir data/fangcun/config` 后，工具注册表会暴露这些发布范围内的工具：

- 基础校验：`get_rule`、`check_judou`、`check_prosody`、`check_rhyme_repeat`。
- 例词与查询：`example_lookup`、`rule_lookup`、`char_lookup`、`rhyme_lookup`、`rhyme_list`、`phrase_suggest`、`allusion_search`。
- 生成后检查：`repetition`、`imagery`。
- 修复与风格：`single_char_repeat_repair`、`substring_repeat_repair`、`style_fit`、`style_candidate_rewrite`。

精确输入、输出和模型可见 schema 见 [docs/TOOLS.md](docs/TOOLS.md) 与 [docs/API_CONTRACT.md](docs/API_CONTRACT.md)。

## 仓库结构

```text
configs/                 词牌划分、模型配置、工具集和模板示例
data/fangcun/config/     本地诗学工具使用的抽取数据
docs/                    架构、工具契约、评测指标与发布说明
examples/                用于 smoke test 的 JSONL 示例
scripts/                 批量生成与评测脚本
src/longci_bench/        核心包
tests/                   单元测试
```

## 文档入口

- [文档索引](docs/README.md)
- [架构说明](docs/ARCHITECTURE.md)
- [工具组织](docs/TOOLS.md)
- [API 契约](docs/API_CONTRACT.md)
- [Zero-shot / Few-shot 协议](docs/ZERO_SHOT.md)
- [评测指标](docs/EVALUATION_METRICS.md)
- [发布范围](docs/RELEASE_SCOPE.md)

## 发布边界

当前发布范围包括 zero-shot 工具调用、本地诗学工具、评测指标、批量生成评测脚本和可选 FastAPI 服务。RL / training 相关工作暂不进入公开发布面，后续会在工具契约和最终校验稳定后作为独立模块重新审阅。

## 许可证

LongCi Bench 使用 [MIT License](LICENSE) 发布。
