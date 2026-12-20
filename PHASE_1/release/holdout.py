"""Fresh paired stress tests authored after V22 inference was frozen. No copied demo data."""

import argparse
import json
from pathlib import Path

CASES = [
    (
        "numeric_vs_lexical",
        {
            "vault.csv": "asset_id,pressure,lot\nQ03,8,030\nQ08,10,100\nQ04,10,008\nQ01,-11,002\n",
        },
        [
            (
                "Which assets have the highest pressure? Include all ties. Return asset IDs only.",
                "asset_id\nQ08\nQ04\n",
            ),
            (
                "Report the exact lot codes, including leading zeroes, for assets with the lowest pressure.",
                "lot\n002\n",
            ),
        ],
    ),
    (
        "identity_vs_value",
        {
            "reviews.csv": "id,body,votes,active\nk10,Sealed,75,no\nk11,Steel,8,yes\nk12,Frost,12,yes\n",
        },
        [
            (
                "Among active reviews, which review has the highest votes? Return the body only.",
                "body\nFrost\n",
            ),
            (
                "Among active reviews, return only the ID of the review with the highest votes.",
                "id\nk12\n",
            ),
        ],
    ),
    (
        "mentions_vs_keys",
        {
            "routes.md": "# Service notes\nRoute AB1234 is named Silver Reef.\n"
            "The morning ferry for route AB1234 is known as Silver Reef.\n"
            "Route CD4567 is named High Ridge. Its schedule mentions Silver Reef as a connecting route.\n",
            "rides.csv": "route_id,rider,fare\nAB1234,A,2\nAB1234,A,3\nAB1234,B,4\nCD4567,C,15\n",
        },
        [
            ('How many distinct riders used the route named "Silver Reef"?', "riders\n2\n"),
            (
                'What total fare was collected for the route named "Silver Reef"? Count every ride.',
                "fare\n9\n",
            ),
        ],
    ),
    (
        "parent_vs_child",
        {
            "stores.csv": "store_id,store_name,district,capacity\ns1,Lime,West,9\ns2,Oak,West,15\ns3,Fir,East,8\n",
            "orders.csv": "order_id,store_id,units\nA,s1,7\nB,s1,8\nC,s2,8\nD,s3,24\n",
        },
        [
            (
                "In the West district, list store names where the mean units per order exceeds 7.6.",
                "store_name\nOak\n",
            ),
            (
                "In the West district, list store names where any order exceeds 7.6 units.",
                "store_name\nLime\nOak\n",
            ),
        ],
    ),
]


def build(root):
    for group, (kind, files, pair) in enumerate(CASES):
        for k, (question, gold) in enumerate(pair):
            name = f"task_{group * 2 + k + 1}"
            folder = root / "input" / name
            (folder / "context").mkdir(parents=True, exist_ok=False)
            record = {"task_id": name, "difficulty": kind, "question": question}
            (folder / "task.json").write_text(json.dumps(record), encoding="utf-8")
            for path, text in files.items():
                (folder / "context" / path).write_text(text, encoding="utf-8")
            output = root / "output" / name
            output.mkdir(parents=True, exist_ok=False)
            (output / "gold.csv").write_text(gold, encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    build(parser.parse_args().root)
