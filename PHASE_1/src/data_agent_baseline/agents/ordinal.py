"""Recognize parent-plus-ordinal identifiers from source examples."""
import csv
import re
from itertools import islice

from data_agent_baseline.tools.catalog import files

ORDINAL = re.compile(r"\b(\d{1,6})(?:th|st|nd|rd)\s+([a-z]+)\b", re.I)


def ordinal_key(task):
    match = ORDINAL.search(task.question)
    if not match:
        return ""
    number, noun = match.groups()
    for _, path in files(task):
        if path.suffix.casefold() != ".csv":
            continue
        try:
            with path.open(encoding="utf-8-sig", newline="") as stream:
                sample = list(islice(csv.DictReader(stream), 64))
        except (ValueError, csv.Error, OSError):
            continue
        if len(sample) < 4:
            continue
        keys = [k for k in sample[0] if k and re.fullmatch(r"\w+_id", k, re.I)]
        for detail in keys:
            if detail.casefold() != noun.casefold() + "_id":
                continue
            for parent in keys:
                if parent == detail:
                    continue
                if not all(r[parent] and re.fullmatch(re.escape(r[parent]) + r"_[1-9]\d*",
                                                       r[detail] or "") for r in sample):
                    continue
                return detail, parent, number


def ordinal_hint(task):
    key = ordinal_key(task)
    if not key:
        return ""
    detail, parent, number = key
    return (f"\nObserved {detail} = {parent} plus underscore plus integer. "
            f"Match {detail} = {parent} || '_{number}' directly. Do not rank "
            "strings or use row_number for this ordinal. If first occurrence "
            "order is needed use a separate row_number() over () on the input "
            "before filtering, then order groups by MIN of that input position.")
