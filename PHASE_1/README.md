# DSAA 4032 · Phase 1 data agent (V23-L)

V23-L uses inference commit `7850a19`. The ZIP includes source, experiment
scripts, uv.lock and a portable Windows x64 Python runtime. Start in the
extracted directory containing this README. A Git checkout has source only.
For a checkout use the uv route below.

The agent keeps V22's 16-action loop and checks a named period measure against
the projection of complete SQL tuples. A unique mapping of columns and a
multiset match are required. This last check uses no additional model calls.
The V23-L row of Table 3 in the report corresponds to this package. The
[experimental branch](https://github.com/peihanZENG/kddcup2026-data-agents-starter-kit/tree/peihan/v23-verifier/PHASE_1)
contains the separate P0 recovery and P1 independent verifier experiments.

**For grading on Windows**, extract the ZIP, create and edit the YAML
configuration in Section 2, then run `run-benchmark` in Section 3. The
offline checks in Section 1 need no course account. Section 4 is optional.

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
The unit suite contains 110 tests. SHA256SUMS covers the files supplied in the ZIP.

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
Use forward slashes on POSIX. The last command above already creates the YAML copy.

## 2. Supply inputs and model access

On Windows create the local configuration once from the extracted ZIP root.
Skip this command if the local file already exists.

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

## 3. Run the agent

The first two commands inspect local inputs. The third makes real model
requests on one task. The fourth runs the full batch, including that task,
so omit the single-task command if you only need one full evaluation.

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

Run these commands from the same extracted root, using the public Demo for
which you have references. Set these variables again in a new PowerShell session.

```powershell
$env:PYTHONPATH = (Resolve-Path src).Path
$env:PYTHONUTF8 = "1"
```

Every fresh `run_dev.py` batch sends model requests. Do not repeat a paid
run just to analyze it. Reuse an existing run from this driver when available.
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

Run two additional sets of synthetic pairs with the same workflow.
The script arguments below name new, empty dataset directories.

```powershell
.\runtime\python.exe release/holdout.py artifacts/holdout_v22
.\runtime\python.exe release/contrasts23.py artifacts/contrasts23
```

Pass their input subdirectories to run_dev.py using separate run IDs and
their dataset roots to evaluate.py. To compare the projection with V22
on the same actions, run experiments/ablate.py on a sealed run under each
source revision with the matching src directory on PYTHONPATH. Use
--require-same only with the original revision. Compare the percentage
stage with the archived output. The other release tools support these checks.

```powershell
.\runtime\python.exe release/history_cost.py artifacts/runs/replica data/public/input
.\runtime\python.exe release/compare.py artifacts/runs/control artifacts/runs/replica data/public artifacts/comparison.json
```

For the second command only, supply a second sealed run called `control`,
e.g. a run produced by V22 with the same public dataset. Both directories
must contain `manifest.json`, `summary.json` and the per-task completion
records written by `experiments/run_dev.py`. A standard CLI benchmark
does not produce these extra integrity records.

The history measurement holds actions fixed and reports character counts.
Table 2 used the first V22 run. A worker killed at the deadline may have
no saved history. Such tasks are listed in `timeouts_without_history`.
The comparison keeps those failures and elapsed times, leaves their token
cells blank, marks the reported token sum as a lower bound and suppresses
the token percentage change. This is why Table 3 has a lower bound for
V23-L. The course's hidden scores cannot be computed from these diagnostics.

## Provenance

Based on the [HKUSTDial Phase 1 starter kit](https://github.com/HKUSTDial/kddcup2026-data-agents-starter-kit/tree/069ee5b/PHASE_1).
The agent combines source discovery, DuckDB federation, document views, compact history,
schema-based checks and evidence-backed projections. It runs one task at a time
under the default course config. The ZIP excludes course data, historical runs,
personal configuration and the separately submitted report. Runtime licenses
are retained with the interpreter and installed packages.
