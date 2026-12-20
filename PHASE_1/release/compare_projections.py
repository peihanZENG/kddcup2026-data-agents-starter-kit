"""Swap only the last projection over sealed actions in isolated Python processes."""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("control", "candidate", "run", "dataset", "output"):
        parser.add_argument(key, type=Path)
    parser.add_argument("--from-candidate", action="store_true")
    args = parser.parse_args()
    if not (args.run / "summary.json").exists():
        raise ValueError("Incomplete run")
    report = {}
    for name, root in (("v22", args.control), ("lean", args.candidate)):
        env = {**os.environ, "PYTHONPATH": str(root.resolve() / "src"), "PYTHONUTF8": "1"}
        cmd = [
            sys.executable,
            str(root / "experiments" / "ablate.py"),
            str(args.run),
            "--dataset",
            str(args.dataset),
        ]
        if args.from_candidate == (name == "lean"):
            cmd.append("--require-same")
        result = json.loads(subprocess.check_output(cmd, env=env))
        report[name] = result["percentage"]
        if args.from_candidate == (name == "lean"):
            report["observed"] = result["archived"]
        else:
            delta = result["archived"]
            # The offline comparison is replay -> archive. Reverse if archive is V22.
            report["delta"] = {
                "changed": delta["changed"],
                "gains": delta["gained" if args.from_candidate else "lost"],
                "losses": delta["lost" if args.from_candidate else "gained"],
            }
    if report["lean"]["full"] - report["v22"]["full"] != len(report["delta"]["gains"]) - len(
        report["delta"]["losses"]
    ):
        raise ValueError("Difference does not reconcile")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2), encoding="utf8")
    print(
        args.run.name,
        [(report[k]["full"], report[k]["paired"]) for k in ("v22", "lean")],
        report["delta"],
    )


if __name__ == "__main__":
    main()
