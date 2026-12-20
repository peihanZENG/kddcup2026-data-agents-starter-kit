# DSAA 4032 · V23 experimental agent

This checkout contains the P0 and P1 experiments. See [the results and
reproduction instructions](V23.md) for measurements and limitations.
The selected code package is on [peihan/v23-lean](https://github.com/peihanZENG/kddcup2026-data-agents-starter-kit/tree/peihan/v23-lean/PHASE_1).
The V22 control remains at 5be1810.

For this source checkout follow the uv setup below. The V23 experiment
uses 16 normal actions, recovery_steps (default 4, bounded to 0–6) and
verification (tree, check, or the quoted string "off"). Run each experiment
in a fresh directory. Verify the source and policy with --resume. The test
suite has 121 tests. The following V21 archive instructions are historical.

## V21 package instructions

The course ZIP contains the V21 inference source from commit `bedcbe4`, the
evaluation tools at `bce9406`, and a portable Windows x64 runtime. Commands
below start in the extracted directory containing this README. The GitHub
checkout has source only. For that checkout use the uv route below.

## 1. Start the environment

**Windows 10/11 x64, PowerShell.** Extract the entire archive to a short writable
path such as `C:\DA`. No Python installation or dependency download is required.
The bundled CPython 3.10.18 and installed wheels live under `runtime`. The launcher
selects this interpreter and the adjacent `src` tree. Test without data, network
access beyond loopback, or API credentials.

```powershell
.\run.cmd --help
.\runtime\python.exe -I release\smoke.py
$env:PYTHONPATH = (Resolve-Path src).Path
$env:PYTHONUTF8 = "1"
.\runtime\python.exe -s -m unittest discover -s experiments
```

The smoke test serves two scripted responses locally and checks that a temporary
CSV sums to 13 through the actual CLI and task worker. It does not test Qwen accuracy.
The unit suite contains 94 tests. SHA256SUMS covers the files supplied in the ZIP.

**Alternative using uv with internet access** (e.g. Linux x86-64, or a Git checkout).
Install uv, then use the commands below in a POSIX shell. The dependency specification
is in pyproject.toml and uv.lock. The development machine used uv 0.7.13.
Only the Windows environment was used for the reported model runs.

```sh
uv python install 3.10.18
uv sync --frozen --python 3.10.18
export PYTHONUTF8=1
uv run --frozen python release/smoke.py
uv run --frozen python -m unittest discover -s experiments
cp configs/react_baseline.example.yaml configs/react_baseline.local.yaml
```

For the remaining commands replace `.\run.cmd` with `uv run --frozen dabench`
and `.\runtime\python.exe` with `uv run --frozen python` on this route.

## 2. Supply inputs and model access

On Windows create the local configuration once.

```powershell
Copy-Item configs/react_baseline.example.yaml configs/react_baseline.local.yaml
```

Edit the copy. Set `agent.api_base` to the course OpenAI-compatible base URL
(including its version prefix if applicable) and `agent.api_key` to a valid key.
Quote both strings in YAML. Set `dataset.root_path` to the directory directly
containing task folders, e.g. `D:/evaluation/input`. Relative dataset and output
paths resolve from this project root. Use a writable output directory. For the
public Demo place input under `data/public/input`. For example, the folder
`task_269` contains `task.json` (task_id, difficulty, question) and `context/`
with the original files. No reference output is required for inference.

Keep qwen3.5-35b-a3b, temperature 0, 16 steps, one worker, timeout 600 s
and a null run_id for automatically named output folders. The service controls
seed 1024 and context limit 262144 in course evaluation. The client sends
model, messages and temperature. Avoid simultaneous launches in the same output
directory because automatic IDs have one-second resolution.

The starter kit can execute model-generated Python. Run with a low-privilege
account in an isolated evaluation environment with only intended inputs and
a scoped model credential. The Python worker is not a security sandbox.
Keep local configs and traces private. Do not expose reference outputs to inference.

## 3. Run

```powershell
.\run.cmd status --config configs/react_baseline.local.yaml
.\run.cmd inspect-task task_269 --config configs/react_baseline.local.yaml
.\run.cmd run-task task_269 --config configs/react_baseline.local.yaml
.\run.cmd run-benchmark --config configs/react_baseline.local.yaml
```

Replace task_269 with an existing task ID for another dataset. The last command
processes every task, or append `--limit 3` for a short trial. Read the printed
run directory. The default prediction is
`artifacts/runs/<run_id>/<task_id>/prediction.csv` with UTF-8 headers.
Check trace.json for succeeded and failure_reason, and summary.json for a batch.
A failed task may have no CSV. A header alone is empty. Treat both as failures.
The CLI may exit normally after recording such failures.

## 4. Reproduce the report diagnostics

Use the unit-test environment variables above for all Windows experiment commands.
Keep the default output root and choose a new run ID. This serial driver adds
per-task timing and integrity checks. To resume the identical job append
`--resume` to the first command. Only after inference, make the public references
available at `data/public/output/task_*/gold.csv` for offline analysis.

```powershell
.\runtime\python.exe experiments/run_dev.py replica --full
.\runtime\python.exe experiments/evaluate.py artifacts/runs/replica
.\runtime\python.exe experiments/ablate.py artifacts/runs/replica --require-same
```

The evaluator writes evaluation.json. The replay checks the final answer
against each stored trace, including row order. These are local diagnostics.
Model decisions and service latency can vary. For synthetic controls use a clean
artifacts directory and generate each fixture once. Keep reference files
inaccessible to the model worker.

```powershell
.\runtime\python.exe experiments/transfer.py --build
.\runtime\python.exe experiments/contrast.py
.\runtime\python.exe experiments/run_dev.py transfer --full --inputs artifacts/transfer_v1/input
.\runtime\python.exe experiments/evaluate.py artifacts/runs/transfer --dataset artifacts/transfer_v1
.\runtime\python.exe experiments/run_dev.py contrast --full --inputs artifacts/contrast_v1/input
.\runtime\python.exe experiments/evaluate.py artifacts/runs/contrast --dataset artifacts/contrast_v1
```

## Provenance

Based on the [HKUSTDial Phase 1 starter kit](https://github.com/HKUSTDial/kddcup2026-data-agents-starter-kit/tree/069ee5b/PHASE_1).
V21 adds source discovery, DuckDB federation, document views, compact history,
schema-based checks and evidence-backed projections. It runs one task at a time
under the default course config. The ZIP excludes course data, historical runs,
personal configuration and the separately submitted report. Runtime licenses
are retained with the interpreter and installed packages.
