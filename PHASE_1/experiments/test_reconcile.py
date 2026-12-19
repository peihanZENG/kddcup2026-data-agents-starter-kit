from types import SimpleNamespace
from unittest import TestCase

from data_agent_baseline.agents.reconcile import percentage_projection, reconcile


def query(i, sql, rows, columns):
    return {"action": "query_data", "action_input": {"sql": sql}, "ok": True, "step_index": i,
            "observation": {"content": {"rows": rows, "columns": columns, "truncated": False,
                                        "row_count": len(rows)}}}


def trace(queries):
    result = queries[-1]["observation"]["content"]
    return {"steps": queries, "succeeded": True,
            "answer": {"columns": result["columns"], "rows": result["rows"]}}


class ReconciliationTest(TestCase):
    def test_percentage(self):
        q = "What percentage of orders are paid?"
        t = trace([query(1, "SELECT 100 * n / total FROM t", [[3, 4, 75.0]],
                         ["paid_count", "total_orders", "percentage_paid"])])
        t["steps"].append({"action": "answer", "action_input": {"source_step": 1}})
        self.assertEqual(percentage_projection(q, t)["answer"]["rows"], [[75.0]])
        self.assertIs(percentage_projection(q + " Also show the total.", t), t)
        t["answer"]["rows"][0][2] = 74.99
        self.assertIs(percentage_projection(q, t), t)
        t["answer"]["rows"][0] = [0, 0, 0]
        self.assertIs(percentage_projection(q, t), t)

    def test_dimensions(self):
        q = "List names and funding types of schools from a district."
        t = trace([query(1, "SELECT * FROM x", [["A", "D", None]],
                         ["sname", "dname", "Charter Funding Type"])])
        self.assertIs(reconcile(SimpleNamespace(question=q), t), t)
        self.assertIs(reconcile(SimpleNamespace(question=q + " Include district names."), t), t)

    def test_child_filter(self):
        q = SimpleNamespace(question="Count items of color red or blue.")
        t = trace([query(1, "SELECT DISTINCT a.box_id FROM item a JOIN boxes b ON "
                         "a.box_id = b.id WHERE b.flag = 'Y' AND (a.color = 'r' OR a.color = 'b')",
                         [["ABC"]], ["box_id"]),
                   query(2, "SELECT COUNT(*) AS n FROM item WHERE box_id = 'ABC'", [[7]], ["n"])])
        self.assertIs(reconcile(q, t), t)
        t["steps"][0]["observation"]["content"]["rows"] = [["OTHER"]]
        self.assertIs(reconcile(q, t), t)

    def test_enumeration(self):
        task = SimpleNamespace(question="List all orders in zone 2.")
        sql = "SELECT order_id, zone FROM orders WHERE zone=2"
        t = trace([query(i, sql, [[n, 2] for n in range(100)], ["order_id", "zone"])
                   for i in (1, 2)])
        t["answer"]["rows"] = t["answer"]["rows"][:-1]
        self.assertIs(reconcile(task, t), t)
        t = trace(t["steps"])
        out = reconcile(task, t)
        self.assertEqual(out["answer"]["rows"], [[i] for i in range(100)])
        self.assertIs(reconcile(task, out), out)
        t["steps"][0]["observation"]["content"]["truncated"] = True
        self.assertIs(reconcile(task, t), t)

    def test_count(self):
        task = SimpleNamespace(question="Count records with color red or blue")
        base = "SELECT count(*) FROM items WHERE group_id='x'"
        filt = " AND color IN ('red', 'blue')"
        t = trace([query(1, "SELECT count(*) FROM items JOIN groups ON true WHERE true" + filt,
                         [[2]], ["n"]), query(2, base + filt, [[2]], ["n"]),
                   query(3, base, [[5]], ["n"])])
        self.assertIs(reconcile(task, t), t)
        t["steps"][0]["observation"]["content"]["rows"] = [[3]]
        self.assertIs(reconcile(task, t), t)

    def test_ordinal(self):
        task = SimpleNamespace(question="Tally the color of the 4th line in each document.")
        sql = "select color from lines where line_id like doc_id || '%_4'"
        t = trace([query(1, sql, [["A"], ["B"]], ["color"])])
        self.assertIs(reconcile(task, t), t)

    def test_status(self):
        task = SimpleNamespace(question="What percentage of items with legal status?")
        sql = "SELECT * FROM items WHERE status IN ('Legal', 'Unrestricted')"
        t = trace([query(1, sql, [[4, 1]], ["total", "no_warning"])])
        t["answer"] = {"columns": ["percentage"], "rows": [[25.0]]}
        self.assertIs(reconcile(task, t), t)
        task.question = "What percentage has legal status or unrestricted status?"
        self.assertIs(reconcile(task, t), t)
