import unittest

from data_agent_baseline.agents.projection import project


def trace(sql, columns, rows):
    table = {"columns": columns, "rows": rows}
    source = {**table, "truncated": False, "row_count": len(rows)}
    return {"succeeded": True, "answer": table, "steps": [
        {"action": "query_data", "step_index": 1, "ok": True, "action_input": {"sql": sql},
         "observation": {"content": source}},
        {"action": "answer", "action_input": {"source_step": 1}},
    ]}


class VerifiedTest(unittest.TestCase):
    def test_verified_prior_result(self):
        q = "Give their consumption status in March 2024."
        t = trace("SELECT CustomerID, Consumption FROM totals",
                  ["CustomerID", "Consumption"], [[1, 9], [2, 5]])
        t["steps"][-1]["action_input"] = {}
        spot = trace("SELECT id FROM detail", ["id"], [[2]])["steps"][0]
        t["steps"].insert(1, {**spot, "step_index": 2})
        t["answer"] = {"columns": ["CustomerID", "Consumption"], "rows": [[2, 5], [1, 9]]}
        self.assertEqual(project(q, t)["answer"]["rows"], [[5], [9]])
        t["answer"]["rows"] = [[2, 9], [1, 5]]
        self.assertIs(project(q, t), t)

    def test_amount_aliases_and_period(self):
        q = "How many times was April more than May?"
        cols = ["april_amount", "may_amount", "times_ratio"]
        t = trace("SELECT a / b FROM amounts", cols, [[9, 4, 2.25]])
        self.assertEqual(project(q, t)["answer"]["rows"], [[2.25]])
        self.assertIs(project(q + " Include both amounts.", t), t)
        q = "Give their consumption status in March of 2024."
        t = trace("SELECT CustomerID, Consumption FROM totals",
                  ["CustomerID", "Consumption"], [[1, 9], [2, 9]])
        self.assertEqual(project(q, t)["answer"]["rows"], [[9], [9]])
        self.assertIs(project("Also " + q, t), t)
        t["steps"][0]["observation"]["content"]["truncated"] = True
        self.assertIs(project(q, t), t)

    def test_supporting_totals(self):
        q = "How many times was revenue in Q1 more than Q2?"
        cols = ["q1_total", "q2_total", "ratio"]
        t = trace("SELECT a / b FROM amounts", cols, [[3, 2, 1.5]])
        self.assertEqual(project(q, t)["answer"], {"columns": ["ratio"], "rows": [[1.5]]})
        self.assertIs(project(q + " Show both totals.", t), t)
        for row in ([3, 0, 1], [3, 2, 1.6], [3, 2, None]):
            bad = trace("SELECT a / b FROM amounts", cols, [row])
            self.assertIs(project(q, bad), bad)

    def test_name_and_field(self):
        q = "What is the number of the employee who arrived at 9?"
        t = trace("SELECT number FROM employees", ["number"], [[5], [7]])
        t["answer"] = {"columns": ["employee_name", "number"], "rows": [["A", 5], ["B", 7]]}
        self.assertEqual(project(q, t)["answer"]["rows"], [[5], [7]])
        self.assertIs(project(q.replace("number", "name and number"), t), t)
        t["answer"]["rows"][1][1] = 6
        self.assertIs(project(q, t), t)

    def test_long_id_list(self):
        q = "List all orders in zone 1."
        sql = "SELECT order_id FROM orders WHERE zone=1"
        rows = [[i] for i in range(60, 0, -1)]
        t = trace(sql, ["order_id"], rows)
        checked = project(q, t)
        self.assertEqual(checked["answer"]["rows"], rows[::-1])
        self.assertIs(project(q, checked), checked)
        for statement in (sql + " ORDER BY order_id DESC", sql + " LIMIT 60"):
            other = trace(statement, ["order_id"], rows)
            self.assertIs(project(q, other), other)
        t["steps"][0]["observation"]["content"]["truncated"] = True
        self.assertIs(project(q, t), t)
