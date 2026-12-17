<div align="center">

# DataAgent-Bench Starter Kit

English | [中文](README.zh.md)

[![Official Website](https://img.shields.io/badge/Official%20Website-Visit%20dataagent.top-0ea5e9?style=for-the-badge&logo=googlechrome&logoColor=white&labelColor=0f172a)](https://dataagent.top)
[![Demo Dataset](https://img.shields.io/badge/Demo%20Dataset-Download%20Phase%201-f59e0b?style=for-the-badge&logo=googledrive&logoColor=white&labelColor=0f172a)](https://drive.google.com/file/d/1c6u5WlFw4KV7CBRyXh5BvFYbKqxhBSbL/view)
[![Discord](https://img.shields.io/badge/Discord-Join%20Community-5865F2?style=for-the-badge&logo=discord&logoColor=white&labelColor=0f172a)](https://discord.com/invite/7eFwJQN3Fx)

</div>

> This Phase 1 fork adds a source inventory, cross-source DuckDB queries, tool routing, bounded history and SQL result references. See the [experiment log](DEVELOPMENT.md) for versions, failures and run IDs.
>
> The [optimization summary in Chinese](OPTIMIZATION_SUMMARY.md) covers document extraction, evidence linking, semantic checks and the 50-task public evaluations.

For a serial local run with validated checkpoints, use `uv run python experiments/run_dev.py my_run --full` with one worker. After an interruption, ensure the original process has exited and append `--resume` to the same command. Evaluate the completed run with `uv run python experiments/evaluate.py artifacts/runs/my_run`. The [competition rules](https://dataagent.top/rules) require a header but ignore its labels. Use `columns_full` and `mean_column_recall` for local column diagnostics. These exclude any special handling for split names and do not assume a penalty weight.

## Overview

| Item | Value |
| --- | --- |
| Dataset input | `data/public/input/` |
| Public demo ground truth | `data/public/output/task_<id>/gold.csv` |
| Hidden test data | `input/` only, no `output/` |
| Entry command | `uv run dabench <command> --config PATH` |
| Default run output | `artifacts/runs/` |

## Quick Start

1. Install `uv` by following the official guide:
   - https://docs.astral.sh/uv/getting-started/installation/
2. On macOS and Linux, the standalone installer is:

   ```bash
   curl -LsSf https://astral.sh/uv/install.sh | sh
   ```

3. Install project dependencies:

   ```bash
   uv sync
   ```

4. Confirm the dataset root is visible:

   ```bash
   uv run dabench status --config configs/react_baseline.example.yaml
   ```

5. Copy the example to `configs/react_baseline.local.yaml` and enter the endpoint and key locally. To reproduce these runs use `qwen3.5-35b-a3b`, temperature 0, 16 steps, one worker and a 600-second task timeout. Leave `run.run_id` empty. The Python tool runs generated code with the process user's permissions. Use an isolated environment without access to sensitive files.

   ```bash
   uv run python -m unittest discover -s experiments -v
   uv run dabench run-benchmark --config configs/react_baseline.local.yaml
   ```

6. After a public run finishes, use `uv run python experiments/evaluate.py artifacts/runs/<run_id>`. Append `--against artifacts/runs/<base_id>` for paired changes. The local diagnostics are saved to `evaluation.json` under the run directory.

## Document evidence and answer review

For documents other than `knowledge.md`, use the relation names shown in the inventory. In DuckDB, `doc_lines` retains source lines and candidate IDs, `doc_entities` groups passages by source and ID, and `doc_facts` preserves extracted observations with line numbers and revision cues. The `doc_records` view leaves conflicting attributes null. Check the original passage and the meaning of shared IDs before joining. Repeated measurements may represent the same entity.

The agent may request one additional check of a risky answer within the step budget. Inspect `review_answer` and `precision_restored` in the local trace. Use `uv run python experiments/run_dev.py <new_id> --panel prose` for document tasks or `--panel semantic` for structured diagnostics. Pass the same panel option to the offline evaluator. Use `--remaining` with a full run to exclude both panels.

The overlapping long-table panel uses `--panel long`. For explicit record enumeration the agent may store up to 500 rows and use a programmatic answer step when two complete results agree on a unique identifier set. Inspect `programmatic` and `source_steps` in that observation. Identical keys do not guarantee correct filters. Header and projection changes are logged under `normalization` and `projection`.

To replay final output transformations on a complete unnormalized run, use `uv run python experiments/replay.py artifacts/runs/<source> <new_id>`. Add `--projection-only` for previously normalized V9 traces. Replay inherits the source inference usage and timings and makes no model requests.

## Dataset

The public demo dataset lives under `data/public/input/`. Each task directory follows this structure:

```text
data/public/input/task_<id>/
├── task.json
└── context/
```

The corresponding public demo answers live separately under `data/public/output/task_<id>/gold.csv`.
Hidden test sets only include `input/`, so there is no `output/` directory there.

`task.json` contains:

- `task_id`
- `difficulty`
- `question`

The `context/` directory may contain one or more of:

- CSV files
- JSON files
- SQLite / DB files
- Text documents

## Configuration

An example config file lives at `configs/react_baseline.example.yaml`.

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

Config fields:

| Field | Meaning |
| --- | --- |
| `dataset.root_path` | Root directory of the public demo `input/` dataset. Relative paths are resolved from the project root. |
| `agent.model` | Model name. |
| `agent.api_base` | OpenAI-compatible API base URL. |
| `agent.api_key` | API key, read directly from the config file. |
| `agent.max_steps` | Maximum ReAct steps per task. |
| `agent.temperature` | Sampling temperature. |
| `run.output_dir` | Output directory for run artifacts. |
| `run.run_id` | Optional run directory name. Defaults to a UTC timestamp if omitted. Must be a single directory name; existing run directories are rejected. |
| `run.max_workers` | Parallel worker count for `run-benchmark`. |
| `run.task_timeout_seconds` | Maximum wall-clock time per task. Set to `0` or a negative value to disable the task-level timeout. |

## CLI

```bash
uv run dabench <command> --config PATH [options]
```

| Command | Purpose | Example |
| --- | --- | --- |
| `status` | Show project paths, config path, dataset root, and public task counts. | `uv run dabench status --config configs/react_baseline.example.yaml` |
| `inspect-task` | Show task metadata and list accessible files under `context/`. | `uv run dabench inspect-task task_1 --config configs/react_baseline.local.yaml` |
| `run-task` | Run the baseline on one task and write outputs. | `uv run dabench run-task task_1 --config configs/react_baseline.local.yaml` |
| `run-benchmark` | Run the baseline across the public dataset. | `uv run dabench run-benchmark --config configs/react_baseline.local.yaml` |

`run-benchmark` also supports `--limit N` to cap the number of tasks.

## Tools

The baseline exposes these tools to the model:

| Tool | Purpose | Inputs |
| --- | --- | --- |
| `list_context` | List files and directories under `context/`. | `max_depth` |
| `read_csv` | Read a CSV preview. | `path`, `max_rows` |
| `read_json` | Read a JSON preview. | `path`, `max_chars` |
| `read_doc` | Preview a document or find keyword matches. | `path`, `max_chars`, optional `query` |
| `query_data` | Query CSV, JSON and SQLite tables together in DuckDB. CSV fields are strings. | `sql`, `limit` |
| `inspect_sqlite_schema` | Inspect tables in a SQLite / DB file. | `path` |
| `execute_context_sql` | Execute read-only SQL against a SQLite / DB file in `context/`. | `path`, `sql`, `limit` |
| `execute_python` | Execute arbitrary Python code inside the task `context/` directory. | `code` |
| `answer` | Submit a table or project a complete stored SQL result. | `columns`, `rows` or `source_step` with optional `columns` |

All file paths passed to tools must be relative to the task `context/` directory.

## Outputs

Each successful task run may produce:

- `trace.json` with actions, observations and available model usage
- `timing.json` with task duration including output writes
- `prediction.csv`

Per-task outputs are written to:

```text
artifacts/runs/<run_id>/<task_id>/
├── trace.json
└── prediction.csv
```

Benchmark runs also write:

```text
artifacts/runs/<run_id>/summary.json
```

## Contact

- Open issues: https://github.com/HKUSTDial/kddcup2026-data-agents-starter-kit/issues
- Official website: https://dataagent.top
- Discord: https://discord.com/invite/7eFwJQN3Fx
- WeChat official account: `数据智能与分析实验室 DIAL`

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
        Official Website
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
        WeChat Official Account
      </td>
    </tr>
  </table>
</div>

## Main Modules

| Module | Responsibility |
| --- | --- |
| `src/data_agent_baseline/benchmark/dataset.py` | Public dataset loader |
| `src/data_agent_baseline/tools/filesystem.py` | `list_context`, `read_csv`, `read_json`, `read_doc` |
| `src/data_agent_baseline/tools/python_exec.py` | `execute_python` |
| `src/data_agent_baseline/tools/sqlite.py` | `inspect_sqlite_schema`, `execute_context_sql` |
| `src/data_agent_baseline/tools/registry.py` | Tool registration and terminal `answer` |
| `src/data_agent_baseline/agents/prompt.py` | System prompt, task prompt, observation prompt |
| `src/data_agent_baseline/agents/react.py` | ReAct runtime with JSON action protocol |
| `src/data_agent_baseline/run/runner.py` | Single-task and benchmark execution |
