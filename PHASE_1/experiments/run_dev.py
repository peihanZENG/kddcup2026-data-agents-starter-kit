"""Single-worker, fixed development panel. No reference data is loaded."""
import argparse
from pathlib import Path

from data_agent_baseline.config import load_app_config
from data_agent_baseline.run.runner import create_run_output_dir, run_single_task
from evaluate import DEV, DOCUMENTS, PANELS


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_id")
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument("--documents", action="store_true")
    selection.add_argument("--panel", choices=PANELS)
    parser.add_argument("--config", type=Path, default=Path("configs/react_baseline.local.yaml"))
    args = parser.parse_args()
    config = load_app_config(args.config)
    if config.run.max_workers != 1:
        parser.error("The development panel requires max_workers=1")
    _, output = create_run_output_dir(config.run.output_dir, run_id=args.run_id)
    tasks = DOCUMENTS if args.documents else PANELS.get(args.panel, DEV)
    for task in tasks:
        result = run_single_task(task_id=task, config=config, run_output_dir=output)
        print(task, result.succeeded, flush=True)


if __name__ == "__main__":
    main()
