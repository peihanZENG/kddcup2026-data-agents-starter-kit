"""Build a held-out semantic contrast set. Run inference with run_dev.py, separately."""
import json
from pathlib import Path

CASES = [
    (
        "grain",
        {"hubs.csv": "hub_id,hub_label,rent\nA,Aster,90\nB,Birch,10\nC,Cedar,60\nD,Dahlia,40\n",
         "jobs.csv": "job_id,hub_id\nj1,A\nj2,A\nj2,A\nj3,B\nj4,B\nj5,B\nj6,C\nj7,C\nj8,C\nj9,D\n"},
        [
            ("What is the mean rent of hubs handling more than two distinct jobs? Count each hub once.",
             "mean\n35\n"),
            ("For hubs whose rent is above 50, return the total number of distinct jobs they handled.",
             "total\n5\n"),
        ],
    ),
    (
        "scope",
        {"parcels.csv": "sack,parcel,mark\nT,P01,blue\nT,P02,grey\nT,P03,grey\n"
                        "U,P04,grey\nV,P05,green\nV,P06,blue\nW,P07,grey\n"},
        [
            ("How many parcels are in sacks containing at least one blue parcel? "
             "Include every parcel in each qualifying sack.", "count\n5\n"),
            ("How many blue parcels are in sacks that also contain at least one grey parcel?",
             "count\n1\n"),
        ],
    ),
    (
        "owner",
        {"guilds.csv": "guild_id,region\nG1,Hill\nG2,Lake\nG3,Hill\n",
         "deliveries.csv": "guild_id,region,fee,paid\nG1,Lake,10,Y\nG2,Hill,6,Y\n"
                           "G2,Hill,5,N\nG3,Hill,7,Y\nG3,Lake,2,Y\n"},
        [
            ("Show the total paid delivery fee by guild region. The guild's home determines its "
             "region, regardless of delivery destination. Return region and sum.", "region,sum\nHill,19\nLake,6\n"),
            ("Show the total paid delivery fee by delivery region. Use the delivery destination, "
             "regardless of guild home. Return region and sum.", "region,sum\nHill,13\nLake,12\n"),
        ],
    ),
    (
        "revision",
        {"survey.md": "# Field log\nStation AX101 detected moths M3 and M5 during the morning survey.\n"
                      "Station AX202 detected M3 during the same survey.\n"
                      "Correction for station AX101: M5 was a transcription error. Replace M5 with M9.\n"
                      "Station AX101 reported M3 again that afternoon.\n"
                      "Station AX202 detected M9 and M4 in the afternoon.\n"},
        [
            ("After corrections, list each station code and its count of distinct moth tags "
             "across the whole day.", "station,count\nAX101,2\nAX202,3\n"),
            ("Which distinct moth tags were recorded by both stations that day after corrections? "
             "Give only the tags.", "tag\nM3\nM9\n"),
        ],
    ),
]


def build(root):
    for i, (family, files, questions) in enumerate(CASES):
        for j, (question, gold) in enumerate(questions):
            task = f"task_{2*i+j+1}"
            context = root / "input" / task / "context"
            out = root / "output" / task
            context.mkdir(parents=True, exist_ok=False)
            out.mkdir(parents=True, exist_ok=False)
            record = dict(task_id=task, difficulty=family, question=question)
            (context.parent / "task.json").write_text(json.dumps(record), encoding="utf-8")
            for file, text in files.items():
                (context / file).write_text(text, encoding="utf-8")
            (out / "gold.csv").write_text(gold, encoding="utf-8")


if __name__ == "__main__":
    build(Path("artifacts/contrast_v1"))
