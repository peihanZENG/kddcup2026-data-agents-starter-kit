"""Create fixed, paired transfer cases. Run separately from inference and scoring."""
import argparse
import json
from pathlib import Path

ROOT = Path("artifacts/transfer_v1")
CASES = [
    (
        "Which lockers have an average vibration score above 7.5 in the blue zone? Give names only.",
        "List only locker names in zone blue whose mean vibration reading exceeds 7.5.",
        {"lockers.csv": "name,zone,average_vibration_score,peak_score\n"
                        "Pine,blue,7.5,11\nElm,blue,8,10\nOak,red,9,9\nAsh,blue,6,12\nFir,blue,8.5,10\n"},
        {"bins.csv": "locker_name,area,mean_vibration,maximum_reading\n"
                     "Fir,blue,8.5,10\nAsh,blue,6,12\nOak,red,9,9\nElm,blue,8,10\nPine,blue,7.5,11\n"},
        "name\nElm\nFir\n",
    ),
    (
        "How many distinct gliders had a night inspection by a senior technician? Return a count.",
        "Count gliders once each if a senior technician inspected them at night.",
        {"technicians.csv": "tech_id,grade\na,senior\nb,junior\nc,senior\n",
         "inspections.csv": "tech_id,glider,shift\na,G1,night\nc,G1,night\nb,G2,night\na,G3,day\nc,G4,night\n"},
        {"roster.csv": "staff_key,rank\nc,senior\nb,junior\na,senior\n",
         "visits.csv": "staff_key,aircraft_code,period\nc,G4,night\na,G3,day\nb,G2,night\nc,G1,night\na,G1,night\n"},
        "count\n2\n",
    ),
    (
        "What percentage of permits with a recorded legal status were renewed? Include all nonblank statuses.",
        "Of permits with any non-empty legal status, give the percentage renewed. All status values qualify.",
        {"permits.csv": "permit,status,renewed\nA,legal,yes\nB,restricted,no\nC,pending,no\nD,legal,yes\nE,,yes\n"},
        {"licenses.csv": "permit_code,legal_state,renewal\nE,,yes\nD,legal,yes\nC,pending,no\nB,restricted,no\nA,legal,yes\n"},
        "percentage\n50\n",
    ),
    (
        "Give each depot name and its number of distinct returned crates. Include depots with zero returns.",
        "For every depot, list its name and count unique returned crates, even if none were returned.",
        {"depots.csv": "depot_id,name\n1,North\n2,South\n3,East\n",
         "returns.md": "# Return log\nCrate B7 was returned at depot 1.\n\n"
                       "The second scan at depot 1 was also B7.\n\nCrates M6 and N8 came back to depot 2.\n"},
        {"sites.csv": "site_code,depot_label\n3,East\n2,South\n1,North\n",
         "receipts.md": "# Crates received\nSite 2 accepted M6 and N8.\n\n"
                        "Site 1 scanned B7 twice on return.\n"},
        "name,count\nNorth,1\nSouth,2\nEast,0\n",
    ),
]


def build(root):
    for i, (question, paraphrase, original, renamed, gold) in enumerate(CASES):
        for j, (kind, text, files) in enumerate([
            ("base", question, original), ("paraphrase", paraphrase, original),
            ("schema_and_order", paraphrase, renamed),
        ]):
            name = f"task_{3*i+j+1}"
            context = root / "input" / name / "context"
            output = root / "output" / name
            context.mkdir(parents=True, exist_ok=False)
            output.mkdir(parents=True, exist_ok=False)
            record = dict(task_id=name, difficulty=kind, question=text)
            (context.parent / "task.json").write_text(json.dumps(record), encoding="utf-8")
            for path, content in files.items():
                (context / path).write_text(content, encoding="utf-8")
            (output / "gold.csv").write_text(gold, encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build", action="store_true")
    parser.add_argument("--run")
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()
    if args.build:
        build(ROOT)
    if args.run:
        from dataclasses import replace
        from checkpoints import run
        from data_agent_baseline.benchmark.dataset import DABenchPublicDataset
        from data_agent_baseline.config import DatasetConfig, load_app_config

        cfg = load_app_config(Path("configs/react_baseline.local.yaml"))
        inputs = (ROOT / "input").resolve()
        names = DABenchPublicDataset(inputs).list_task_ids()
        if len(names) != 3 * len(CASES):
            raise ValueError("Build a complete transfer suite first")
        run(replace(cfg, dataset=DatasetConfig(inputs)), args.run, names, args.resume)


if __name__ == "__main__":
    main()
