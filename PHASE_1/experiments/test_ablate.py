from copy import deepcopy
from types import SimpleNamespace
from unittest import TestCase

from ablate import paired, stages
from test_reconcile import query, trace


class ReplayTest(TestCase):
    def test_aligned_rows_with_duplicates(self):
        ref = [("name", "n"), ("A", "3"), ("B", "6"), ("B", "6")]
        self.assertTrue(paired([("x", "v"), ("B", "6"), ("B", "6"), ("A", "3.0")], ref))
        self.assertFalse(paired([ref[0], ("B", "3"), ("A", "6"), ("B", "6")], ref))
        self.assertFalse(paired(ref[:-1], ref))

    def test_rebuild_before_projection(self):
        task = SimpleNamespace(task_id="task_1", question="What percentage of orders are paid?")
        t = trace([query(1, "SELECT n, total, 100*n/total FROM t", [[3, 4, 75.0]],
                         ["paid_count", "total_orders", "percentage_paid"])])
        t["steps"].append({"action": "answer", "action_input": {"source_step": 1},
                           "observation": {}, "ok": True})
        t.update(task_id=task.task_id, answer={"columns": ["percentage_paid"], "rows": [[75.0]]},
                 percentage_projection={"source_step": 1})
        before = deepcopy(t)
        result = dict(stages(task, t))
        self.assertEqual(result["submitted"]["answer"]["rows"], [[3, 4, 75.0]])
        self.assertEqual(result["percentage"]["answer"], t["answer"])
        self.assertEqual(before, t)

    def test_failure_is_never_rescued(self):
        task = SimpleNamespace(task_id="task_1", question="What percentage?")
        t = {"task_id": task.task_id, "steps": [], "succeeded": False, "answer": None}
        self.assertTrue(all(v["answer"] is None for _, v in stages(task, t)))
