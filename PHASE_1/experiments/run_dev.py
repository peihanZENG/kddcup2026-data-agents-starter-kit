"""Single-worker, fixed development panel. No reference data is loaded."""
import argparse
from dataclasses import replace
from pathlib import Path

from data_agent_baseline.config import load_app_config
from data_agent_baseline.benchmark.dataset import DABenchPublicDataset
from checkpoints import run
from evaluate import DEV, DOCUMENTS, PANELS


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_id")
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument("--documents", action="store_true")
    selection.add_argument("--full", action="store_true")
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--inputs", type=Path,
                        help="Use a separate input/ folder for a full transfer run")
    selection.add_argument("--panel", choices=PANELS)
    parser.add_argument("--config", type=Path, default=Path("configs/react_baseline.local.yaml"))
    args = parser.parse_args()
    config = load_app_config(args.config)
    if args.inputs:
        if not args.full or args.inputs.name != "input" or not args.inputs.is_dir():
            parser.error("Use --full with an existing input/ directory")
        config = replace(config, dataset=replace(config.dataset, root_path=args.inputs.resolve()),
                         run=replace(config.run, output_dir=Path("artifacts/runs").resolve()))
    if config.run.max_workers != 1:
        parser.error("The development panel requires max_workers=1")
    tasks = DOCUMENTS if args.documents else PANELS.get(args.panel, DEV)
    if args.full:
        tasks = [t.task_id for t in DABenchPublicDataset(config.dataset.root_path).iter_tasks()]
    run(config, args.run_id, tasks, resume=args.resume)


if __name__ == "__main__":
    main()
