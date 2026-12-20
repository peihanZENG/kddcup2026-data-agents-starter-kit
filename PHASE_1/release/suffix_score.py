"""Offline scoring only. Require a complete immutable alternate time-window experiment."""

import argparse
from collections import Counter
from pathlib import Path

import study


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("run", "dataset", "output"):
        parser.add_argument(arg, type=Path)
    args = parser.parse_args()
    manifest = study.checkpoints.load(args.run / "manifest.json")
    stats = Counter()
    for name in manifest["tasks"]:
        src = args.run / name / "trace.json"
        record = study.checkpoints.load(args.output / (name + ".json"))
        assert record["source_trace"] == study.checkpoints.digest(src)
        assert record["primary_fingerprint"] == manifest["fingerprint"]
        primary = study.checkpoints.load(src)["answer"]
        log = record["verification"]
        final = study.ablate.replay(primary, log)
        if final != record["answer"]:
            raise ValueError(name)
        gold = study.evaluate.table(args.dataset / "output" / name / "gold.csv")
        a, b = (
            study.evaluate.compare(study.ablate.render(x), gold)["columns_full"]
            for x in [primary, final]
        )
        stats.update(
            n=1,
            primary=int(a),
            candidate=int(b),
            seconds=log.get("seconds", 0),
            calls=log.get("calls", 0),
            tokens=study.cost(record["usage"]),
            missing=study.missing(record["usage"]),
        )
        if log.get("calls"):
            print(name, log.get("status"), log.get("selected"), int(a), int(b))
    print(dict(stats))


if __name__ == "__main__":
    main()
