"""Cheap task routing and recovery cues without additional model requests."""
import re

from data_agent_baseline.tools.catalog import DATABASES, files
from data_agent_baseline.tools.evidence import evidence_hint
from data_agent_baseline.tools.query import document_aliases


def route(task):
    paths = [p for _, p in files(task)]
    docs = [p for p in paths if p.suffix.lower() in {".md", ".txt"}
            and p.name.lower() != "knowledge.md"]
    structured = sum(p.suffix.lower() in DATABASES | {".json", ".csv"} for p in paths)
    complex_task = docs or structured >= 3 or re.search(
        r"\b(among|average|ratio|highest|lowest|percentage|compare)\b", task.question, re.I
    )
    hints = []
    if complex_task:
        hints.append("First thought: briefly plan the evidence, joins and output grain. "
                     "Take the first useful action in the same response.")
    if structured:
        hints.append("Start with query_data using the listed table names. "
                     "Check knowledge.md for ambiguous codes or metric definitions. "
                     "Compute across all matching rows, preserving requested order.")
    if docs:
        hints.append(evidence_hint(task, document_aliases(task)))
    elif not structured:
        hints.append("For evidence in documents, locate relevant passages, verify corrections "
                     "and use execute_python on full files for exhaustive counts.")
    hints.append("Project only requested fields. Preserve source column names and separate "
                 "fields, with no extra identifiers. Submit promptly once verified.")
    return "\n" + " ".join(hints)


def recovery(steps, remaining):
    if not steps:
        return ""
    if remaining == 1:
        return "\nFinal step. Submit the supported result with answer now."
    last = steps[-1]
    if len(steps) >= 2:
        if not last.ok and not steps[-2].ok:
            return ("\nRepeated errors. Change tool or simplify the query. Check the tool's "
                    "exact input keys and return one valid JSON object.")
        if any((s.action, s.action_input) == (last.action, last.action_input)
               for s in steps[:-1]):
            return "\nDuplicate action. Use existing evidence or switch tools."
    if remaining <= 3:
        return f"\n{remaining} steps left. Finish computation and reserve one step for answer."
    return ""
