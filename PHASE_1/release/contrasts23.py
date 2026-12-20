"""Independent paired controls written after freezing both V23 policies."""

import argparse
import json
from pathlib import Path

PAIRS = [
    (
        "scope",
        {
            "plots.csv": "plot_id,zone\nA,North\nB,East\nC,West\n",
            "samples.csv": "sample_id,plot_id,colour\na,A,red\nb,A,blue\nc,A,blue\nd,B,red\ne,C,blue\n",
        },
        (
            "How many samples in total came from plots having at least one red sample? Include all colours on those plots.",
            "n\n4\n",
        ),
        (
            "How many red samples were collected in total across all plots? Count only red samples.",
            "n\n2\n",
        ),
    ),
    (
        "owner",
        {
            "publishers.csv": "publisher_id,city\nP1,Bath\nP2,Leeds\n",
            "titles.csv": "title_id,publisher_id,city\nT5,P1,York\nT6,P2,Oxford\nT7,P1,Norwich\n",
        },
        (
            "Return each title ID and its publisher's city. One row per title.",
            "title_id,city\nT5,Bath\nT6,Leeds\nT7,Bath\n",
        ),
        (
            "Return each title ID and its title's city, irrespective of publisher location.",
            "title_id,city\nT5,York\nT6,Oxford\nT7,Norwich\n",
        ),
    ),
    (
        "period_projection",
        {
            "turbines.csv": "unit_id,month,year,output\nR7,April,2021,6\nS3,April,2021,6\nQ2,April,2021,4\nR7,May,2021,9\n"
        },
        (
            "For all turbines, report their output in April 2021. Preserve duplicates. Return only output.",
            "output\n6\n6\n4\n",
        ),
        (
            "For all turbines, return their unit IDs and output in April 2021.",
            "unit_id,output\nR7,6\nS3,6\nQ2,4\n",
        ),
    ),
    (
        "inventory",
        {
            "cargo.csv": "shipment_id,material,approved\n7,silk,yes\n8,wood,yes\n9,wood,yes\n10,coal,no\n"
        },
        (
            "List the distinct materials in approved shipments. Only give materials.",
            "material\nsilk\nwood\n",
        ),
        (
            "List each material in approved shipments and the count of approved shipments for that material.",
            "material,count\nsilk,1\nwood,2\n",
        ),
    ),
]


def build(root):
    for group, (kind, files, *pair) in enumerate(PAIRS):
        for k, (question, gold) in enumerate(pair):
            name = f"task_{group * 2 + k + 1}"
            folder = root / "input" / name
            (folder / "context").mkdir(parents=True, exist_ok=False)
            (folder / "task.json").write_text(
                json.dumps({"task_id": name, "difficulty": kind, "question": question}),
                encoding="utf8",
            )
            for filename, body in files.items():
                (folder / "context" / filename).write_text(body, encoding="utf8")
            output = root / "output" / name
            output.mkdir(parents=True, exist_ok=False)
            (output / "gold.csv").write_text(gold, encoding="utf8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    build(parser.parse_args().root)
