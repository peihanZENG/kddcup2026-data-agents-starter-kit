"""Counterexamples for proof by a projected source relation."""

from copy import deepcopy
from unittest import TestCase

from test_verified import trace

from data_agent_baseline.agents.projection import project


class ProjectedEvidenceTest(TestCase):
    def setUp(self):
        self.question = "Report their yield during March 2027."
        self.t = trace(
            "select farm_id, month, yield from ledger",
            ["farm_id", "month", "yield"],
            [[1, 3, 9], [2, 3, 4], [3, 3, 4]],
        )
        self.t["answer"] = {"columns": ["farm_id", "yield"], "rows": [[3, 4], [1, 9], [2, 4]]}
        self.t["steps"][-1]["action_input"] = {}

    def test_complete_tuples_only(self):
        original = deepcopy(self.t)
        self.assertEqual(project(self.question, self.t)["answer"]["rows"], [[4], [9], [4]])
        self.assertEqual(original, self.t)
        for rows in ([[3, 4], [1, 4], [2, 9]], [[1, 9], [2, 4]], [[3, 4], [1, 9], [3, 4]]):
            current = {**self.t, "answer": {**self.t["answer"], "rows": rows}}
            self.assertIs(project(self.question, current), current)

    def test_explicit_requests(self):
        for q in [
            "Include IDs. " + self.question,
            "Report their IDs and yield during March 2027.",
            "List farm names. " + self.question,
            "Report their yield for each month.",
        ]:
            self.assertIs(project(q, self.t), self.t)

    def test_ambiguous_or_incomplete(self):
        for changes in [
            {"truncated": True},
            {"row_count": 4},
            {"columns": ["farm_id", "YIELD", "yield"]},
            {"columns": ["farm_id", "period", "output"]},
        ]:
            t = deepcopy(self.t)
            t["steps"][0]["observation"]["content"].update(changes)
            self.assertIs(project(self.question, t), t)

    def test_wrong_reference(self):
        self.t["steps"][-1]["action_input"] = {"source_step": 9}
        self.assertIs(project(self.question, self.t), self.t)
