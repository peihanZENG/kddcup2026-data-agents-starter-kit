<div align="center">

# DataAgent-Bench Starter Kit

[English](README.md) | 中文

[![官方网站](https://img.shields.io/badge/Official%20Website-Visit%20dataagent.top-0ea5e9?style=for-the-badge&logo=googlechrome&logoColor=white&labelColor=0f172a)](https://dataagent.top)
[![Demo 数据集](https://img.shields.io/badge/Demo%20Dataset-Download%20Phase%201-f59e0b?style=for-the-badge&logo=googledrive&logoColor=white&labelColor=0f172a)](https://drive.google.com/file/d/1c6u5WlFw4KV7CBRyXh5BvFYbKqxhBSbL/view)
[![Discord](https://img.shields.io/badge/Discord-Join%20Community-5865F2?style=for-the-badge&logo=discord&logoColor=white&labelColor=0f172a)](https://discord.com/invite/7eFwJQN3Fx)

</div>

> 本分支在官方 Phase 1 starter kit 上增加数据目录、DuckDB 跨源查询、工具路由、历史压缩和长表引用。版本选择、失败实验和运行编号见 [开发记录](DEVELOPMENT.md)。
>
> [优化与实验小结](OPTIMIZATION_SUMMARY.md) 汇总文档抽取、跨段关联、语义复核和 50 道公开题的历次实跑结果。

## Overview

| 项目 | 内容 |
| --- | --- |
| 数据输入 | `data/public/input/` |
| 公开 demo 标准答案 | `data/public/output/task_<id>/gold.csv` |
| hidden test 数据 | 仅提供 `input/`，不提供 `output/` |
| 入口命令 | `uv run dabench <command> --config PATH` |
| 默认输出目录 | `artifacts/runs/` |

## 快速开始

1. 请先按照 `uv` 官方安装指南安装 `uv`：
   - https://docs.astral.sh/uv/getting-started/installation/
2. 在 macOS 和 Linux 上，官方独立安装命令为：

   ```bash
   curl -LsSf https://astral.sh/uv/install.sh | sh
   ```

3. 安装项目依赖：

   ```bash
   uv sync
   ```

4. 检查数据集根目录是否可见：

   ```bash
   uv run dabench status --config configs/react_baseline.example.yaml
   ```

5. 将示例复制为 `configs/react_baseline.local.yaml`，仅在本机填写模型地址和密钥。复现实验时设 `agent.model` 为 `qwen3.5-35b-a3b`，`run.max_workers` 为 1，`run.run_id` 留空，保持温度 0、16 步和 600 秒。Windows 下的进程级直连配置见开发记录。运行环境应隔离敏感文件，原有 Python 工具会执行模型生成的代码，工作目录本身不提供访问隔离。

   ```bash
   uv run python -m unittest discover -s experiments -v
   uv run dabench run-benchmark --config configs/react_baseline.local.yaml
   ```

6. 仅在公开集运行结束后，执行 `uv run python experiments/evaluate.py artifacts/runs/<run_id>`。加 `--against artifacts/runs/<base_id>` 可比较逐题得失。评测结果位于该目录的 `evaluation.json`。提交率和严格匹配率均为本地诊断指标。

## 串行续跑与列值诊断

从 `PHASE_1` 运行下列命令可在每题完成后校验并保存进度。保持配置中的 `max_workers=1`，使用新的运行编号。专项复测可将 `--full` 换成 `--panel residual`。

```powershell
uv run python experiments/run_dev.py my_run --full
uv run python experiments/evaluate.py artifacts/runs/my_run
```

中断后先确认旧进程已退出，再用原命令追加 `--resume`。输入、推理源码、任务选择、模型名、温度和运行预算必须一致。已发布的失败题也会跳过。若只运行专项，评价时加同名 `--panel`，评价仅在推理结束后执行。

[官方规则](https://dataagent.top/rules)要求 CSV 有表头，列名本身不参与评分。本地 `columns_full` 统计规范化后完全匹配且没有额外列的题数，`mean_column_recall` 为逐题召回率的均值。保留整行比较以检验不同字段是否仍正确配对。没有套用未确认的惩罚系数或合并姓名的特殊规则。详见[优化小结](OPTIMIZATION_SUMMARY.md)。

## 文档查询与答案复核

除 `knowledge.md` 外，文档会在当前题的 DuckDB 查询中生成关系。用文件主名查实体表，发生名称冲突时以目录里显示的别名为准。举例来说，两份文件都含有编号时，先检查是否代表同一类对象，再用 `entity_id` 连接。不要将多次观测直接当作多个实体计数。

| 表 | 粒度及用途 |
| --- | --- |
| `doc_lines` | 每条原文带来源、行号、候选主标识和关联标识。无标识的正文也可查。 |
| `doc_entities` | 每个文件中的每个实体对应一条合并原文。 |
| `doc_facts` | 每个候选属性值保留来源、行号和修订线索。重复测量应在这里核查。 |
| `doc_records` | 按来源和实体聚合属性。多个不同候选值在汇总中留空。 |

这些标识和属性是规则推断，覆盖数量不能证明含义正确。对高风险候选表，Agent 最多追加一次语义复核，计入步数限制。轨迹中可以检查 `review_answer` 和 `precision_restored`。

最终写出时会核对直接来源列名、未排序的唯一标识集合以及明确指定的请求字段，改动在轨迹的 `normalization` 和 `projection` 中可查。对于明确的全量记录枚举，默认查询可保留最多 500 行。若两种查询返回一致且完整的唯一标识集合，程序可调用一次 `answer`，轨迹中记为 `programmatic`，并保留两个查询步骤号。该步骤占用步数，不产生模型调用。两次查询仍可能共用错误的筛选条件。

运行 `uv run python experiments/run_dev.py <新运行名> --panel prose` 可单独复测文档题，结构化诊断题用 `--panel semantic`。在离线评测命令中附加相同参数。对完整运行可用 `--remaining` 分析两个面板之外的题目。

长表专项使用 `--panel long`，与其他组有交集。离线回放 `uv run python experiments/replay.py artifacts/runs/<原始运行名> <新运行名>` 仅执行最终表格变换，输入须为尚未做列名归一的完整轨迹。对已有 V9 结果加 `--projection-only` 仅检查请求字段。回放继承原始用量与内部耗时，不能与独立实跑相加。

## 数据集

公开 demo 数据集默认位于 `data/public/input/`。每个任务目录结构如下：

```text
data/public/input/task_<id>/
├── task.json
└── context/
```

公开 demo 的标准答案文件单独放在 `data/public/output/task_<id>/gold.csv`。
hidden test set 只提供 `input/`，不会包含 `output/`。

`task.json` 包含：

- `task_id`
- `difficulty`
- `question`

`context/` 中可能包含一种或多种数据：

- CSV 文件
- JSON 文件
- SQLite / DB 文件
- 文本文档

## 配置

示例配置文件位于 `configs/react_baseline.example.yaml`。

```yaml
dataset:
  root_path: data/public/input

agent:
  model: YOUR_MODEL_NAME
  api_base: YOUR_API_BASE_URL
  api_key: YOUR_API_KEY
  max_steps: 16
  temperature: 0.0

run:
  output_dir: artifacts/runs
  run_id:
  max_workers: 4
  task_timeout_seconds: 600
```

配置字段说明：

| 字段 | 含义 |
| --- | --- |
| `dataset.root_path` | 公开 demo `input/` 数据集根目录。相对路径按项目根目录解析。 |
| `agent.model` | 模型名称。 |
| `agent.api_base` | OpenAI-compatible 接口根地址。 |
| `agent.api_key` | API key，直接从配置文件读取。 |
| `agent.max_steps` | 单个任务允许的最大 ReAct 步数。 |
| `agent.temperature` | 模型采样温度。 |
| `run.output_dir` | 运行产物输出目录。 |
| `run.run_id` | 可选，指定运行目录名。不传时默认使用 UTC 时间戳；必须是单个目录名，已存在会报错。 |
| `run.max_workers` | `run-benchmark` 并行 worker 数。 |
| `run.task_timeout_seconds` | 单个任务允许的最长墙钟时间。设为 `0` 或负数可关闭任务级超时。 |

## CLI

```bash
uv run dabench <command> --config PATH [options]
```

| 命令 | 作用 | 示例 |
| --- | --- | --- |
| `status` | 查看项目路径、配置路径、数据集根目录和公开任务数量。 | `uv run dabench status --config configs/react_baseline.example.yaml` |
| `inspect-task` | 查看任务元信息，并列出 `context/` 下可访问文件。 | `uv run dabench inspect-task task_1 --config configs/react_baseline.local.yaml` |
| `run-task` | 对单个任务运行 baseline，并写出结果。 | `uv run dabench run-task task_1 --config configs/react_baseline.local.yaml` |
| `run-benchmark` | 批量运行整个公开数据集。 | `uv run dabench run-benchmark --config configs/react_baseline.local.yaml` |

`run-benchmark` 还支持 `--limit N`，用于限制任务数量。

## Tools

当前暴露给模型的工具有：

| 工具 | 作用 | 输入 |
| --- | --- | --- |
| `list_context` | 列出 `context/` 下的文件和目录。 | `max_depth` |
| `read_csv` | 读取 CSV 预览。 | `path`、`max_rows` |
| `read_json` | 读取 JSON 预览。 | `path`、`max_chars` |
| `read_doc` | 预览文档或检索关键词片段。 | `path`、`max_chars`、可选 `query` |
| `query_data` | 按目录表名在 DuckDB 中连接 CSV、JSON 和 SQLite。CSV 字段按字符串读取。 | `sql`、`limit` |
| `inspect_sqlite_schema` | 查看 SQLite / DB 文件中的表结构。 | `path` |
| `execute_context_sql` | 对 `context/` 内 SQLite / DB 文件执行只读 SQL。 | `path`、`sql`、`limit` |
| `execute_python` | 在任务 `context/` 目录内执行任意 Python 代码。 | `code` |
| `answer` | 提交表格或引用未截断的查询结果。 | `columns` 和 `rows`，或 `source_step` 和可选 `columns` |

所有文件路径都必须是相对于任务 `context/` 目录的相对路径。

## 输出

每个任务运行后可能生成：

- `trace.json`（动作、观察及可用的模型用量）
- `timing.json`（含落盘的单题耗时）
- `prediction.csv`

单任务产物路径：

```text
artifacts/runs/<run_id>/<task_id>/
├── trace.json
└── prediction.csv
```

批量运行还会额外生成：

```text
artifacts/runs/<run_id>/summary.json
```

## Contact

- 问题反馈： https://github.com/HKUSTDial/kddcup2026-data-agents-starter-kit/issues
- 官方网站： https://dataagent.top
- Discord： https://discord.com/invite/7eFwJQN3Fx
- 微信公众号：`数据智能与分析实验室 DIAL`

<div align="center">
  <table>
    <tr>
      <td align="center">
        <a href="https://dataagent.top">
          <img
            src="https://api.qrserver.com/v1/create-qr-code/?size=144x144&data=https://dataagent.top&bgcolor=ffffff&color=111827&margin=8"
            alt="Official website QR code"
            width="144"
          />
        </a>
        <br />
        官方网站
      </td>
      <td align="center">
        <a href="https://discord.com/invite/7eFwJQN3Fx">
          <img
            src="https://api.qrserver.com/v1/create-qr-code/?size=144x144&data=https://discord.com/invite/7eFwJQN3Fx&bgcolor=ffffff&color=111827&margin=8"
            alt="Discord QR code"
            width="144"
          />
        </a>
        <br />
        Discord
      </td>
      <td align="center">
        <img
          src="https://dataagent.top/HKUSTGZ_DIAL.jpg"
          alt="WeChat official account QR code"
          width="144"
        />
        <br />
        微信公众号
      </td>
    </tr>
  </table>
</div>

## 主要模块

| 模块 | 责任 |
| --- | --- |
| `src/data_agent_baseline/benchmark/dataset.py` | 公开数据集加载器 |
| `src/data_agent_baseline/tools/filesystem.py` | `list_context`、`read_csv`、`read_json`、`read_doc` |
| `src/data_agent_baseline/tools/python_exec.py` | `execute_python` |
| `src/data_agent_baseline/tools/sqlite.py` | `inspect_sqlite_schema`、`execute_context_sql` |
| `src/data_agent_baseline/tools/registry.py` | 工具注册与终止型 `answer` |
| `src/data_agent_baseline/agents/prompt.py` | system prompt、task prompt、observation prompt |
| `src/data_agent_baseline/agents/react.py` | 基于 JSON action 协议的 ReAct runtime |
| `src/data_agent_baseline/run/runner.py` | 单任务和批量运行逻辑 |
