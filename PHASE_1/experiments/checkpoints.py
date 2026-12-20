"""Atomic task publication for local, serial experiments. No reference data."""
from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path
from uuid import uuid4

from data_agent_baseline.config import PROJECT_ROOT
from data_agent_baseline.run.runner import (
    TaskRunArtifacts, create_run_output_dir, resolve_run_id, run_single_task,
)


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def fingerprint(config, tasks):
    source = PROJECT_ROOT / "src"
    inputs = config.dataset.root_path
    info = {
        "model": config.agent.model, "temperature": config.agent.temperature,
        "steps": config.agent.max_steps, "timeout": config.run.task_timeout_seconds,
        "recovery": config.agent.recovery_steps,
        "verification": config.agent.verification,
        "tasks": tasks,
        "code": {p.relative_to(source).as_posix(): digest(p) for p in source.rglob("*.py")},
        "inputs": {p.relative_to(inputs).as_posix(): digest(p) for task in tasks
                   for p in (inputs / task).rglob("*") if p.is_file()},
    }
    return hashlib.sha256(json.dumps(info, sort_keys=True).encode()).hexdigest()


def write_json(path, data):
    temp = path.with_suffix("." + uuid4().hex + ".tmp")
    temp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    temp.replace(path)


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def artifact(folder, task, seal=False):
    trace = folder / "trace.json"
    prediction = folder / "prediction.csv"
    timing = folder / "timing.json"
    result = load(trace)
    success = result["succeeded"]
    if (result["task_id"] != task or prediction.exists() != success
            or not 0 <= load(timing)["wall_seconds"] < float("inf")):
        raise ValueError(f"Inconsistent output for {task}")
    files = [trace, timing]
    if success:
        with prediction.open(encoding="utf-8-sig", newline="") as stream:
            rows = list(csv.reader(stream, strict=True))
        answer = result["answer"]
        expected = [answer["columns"]] + [
            ["" if cell is None else str(cell) for cell in row] for row in answer["rows"]]
        if not rows or rows != expected or not rows[0] or any(len(r) != len(rows[0]) for r in rows):
            raise ValueError(f"CSV disagrees with trace for {task}")
        files.append(prediction)
    hashes = {f.name: digest(f) for f in files}
    marker = folder / "completed.json"
    if seal:
        write_json(marker, hashes)
    elif load(marker) != hashes:
        raise ValueError(f"Changed output for {task}")
    return TaskRunArtifacts(task, folder, prediction if success else None, trace, success,
                            result.get("failure_reason"))


def run(config, run_id, tasks, resume=False):
    if config.run.max_workers != 1 or not tasks or len(set(tasks)) != len(tasks):
        raise ValueError("Require serial execution and distinct task IDs")
    run_id = resolve_run_id(run_id)
    manifest = {"tasks": tasks, "fingerprint": fingerprint(config, tasks)}
    if resume:
        root = config.run.output_dir / run_id
        if load(root / "manifest.json") != manifest:
            raise ValueError("Inputs, code, configuration or task selection changed")
    else:
        _, root = create_run_output_dir(config.run.output_dir, run_id=run_id)
        write_json(root / "manifest.json", manifest)
    done = {t: artifact(root / t, t) for t in tasks if (root / t).exists()}
    if (root / "summary.json").exists():
        if len(done) != len(tasks):
            raise ValueError("Missing published task in a completed run")
        return root
    # A crash before publication leaves an isolated staging directory, never a final task.
    staging = root / (".staging-" + uuid4().hex)
    staging.mkdir()
    for task in tasks:
        if task in done:
            continue
        run_single_task(task_id=task, config=config, run_output_dir=staging)
        item = artifact(staging / task, task, seal=True)
        item.task_output_dir.rename(root / task)
        done[task] = artifact(root / task, task)
        print(task, item.succeeded, flush=True)
    staging.rmdir()
    write_json(root / "summary.json", {
        "run_id": run_id, "task_count": len(done), "max_workers": 1,
        "succeeded_task_count": sum(t.succeeded for t in done.values()),
        "tasks": [done[t].to_dict() for t in tasks],
    })
    return root
