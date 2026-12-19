"""Cross-domain controls for advisory hints and final reviews."""
from unittest import TestCase

from data_agent_baseline.agents.intent import conflict, intent
from data_agent_baseline.agents.runtime import StepRecord
from data_agent_baseline.agents.semantics import review


class ScopeTransferTest(TestCase):
    def test_count_is_not_display_metric(self):
        for field in ("age", "size", "price"):
            q = f"What is the average {field} of machines processing more than 7 jobs?"
            schema = {"machines": ["id", field], "jobs": ["machine_id"]}
            sql = "SELECT avg(" + field + ") FROM machines WHERE id=10"
            self.assertNotIn(field + " > 7", intent(q, "", schema))
            self.assertNotIn(field + " > 7", conflict(q, sql, [field], schema))

    def test_bare_generic_attribute(self):
        q = "Which shipment has crate number below 12?"
        self.assertNotIn("orders.number", intent(q, "", {"orders": ["number"]}))

    def test_exact_attribute_over_alias(self):
        for attr in ("type", "category", "region"):
            schema = {"depots": ["depot_id", attr], "entries": ["depot_id", "label", "fee"]}
            q = f"Identify the {attr} of depot entries and their total fee."
            sql = f"SELECT label AS {attr}, sum(fee) FROM entries GROUP BY label"
            self.assertIn("depots." + attr, conflict(q, sql, [], schema))
            self.assertFalse(conflict(q, sql, [], {"entries": schema["entries"]}))
            correct = f"SELECT d.{attr}, sum(fee) FROM entries JOIN depots d USING(depot_id) GROUP BY d.{attr}"
            self.assertFalse(conflict(q, correct, [], schema))

    def test_inflected_field(self):
        for verb, field in (("ranked", "rank"), ("scored", "score"), ("rated", "rate")):
            q = f"Which team {verb} second?"
            schema = {"entries": ["position", field]}
            self.assertIn("entries." + field, intent(q, "", schema))
            self.assertNotIn("entries." + field, intent(q, "", {"entries": ["position"]}))

    def test_intervening_failure(self):
        q = "Which readings were recorded at 1:05:07?"
        rows = [["a"], ["b"]]
        table = dict(columns=["name"], rows=rows, truncated=False, row_count=len(rows))
        step = StepRecord(1, "", "query_data", {"sql": "SELECT name FROM x"}, "",
                          {"content": table}, True)
        error = StepRecord(2, "", "__error__", {}, "", {}, False)
        candidate = {"columns": ["name"], "rows": rows[:1]}
        self.assertIn("second", review(q, candidate, [step, error]))
        python = StepRecord(3, "", "execute_python", {}, "", {}, True)
        self.assertFalse(review(q, candidate, [step, error, python]))

    def test_long_request(self):
        q = "List all shipments for destination K."
        rows = [[i, "K", 8] for i in range(88)]
        data = dict(columns=["shipment_id", "destination", "price"], rows=rows,
                    row_count=len(rows), truncated=False)
        step = StepRecord(1, "", "query_data", {"sql": "SELECT * FROM shipments"}, "",
                          {"content": data}, True)
        message = review(q, data, [step])
        self.assertIn('"source_step": 1', message)
        self.assertIn('"shipment_id"', message)
        self.assertNotIn('"shipment_id"', review(q + " Include all fields.", data, [step]))
        data["truncated"] = True
        self.assertNotIn('"shipment_id"', review(q, data, [step]))

    def test_identifier_alias(self):
        sql = "SELECT id, body FROM reports ORDER BY score DESC LIMIT 1"
        q = "What is the highest rated report?"
        self.assertIn("text", conflict(q, sql, ["report_id"]))
        self.assertFalse(conflict(q.replace("report", "report identifier"), sql, ["report_id"]))
        self.assertFalse(conflict(q, sql, ["body"]))

    def test_last_rescue_step(self):
        from types import SimpleNamespace
        from data_agent_baseline.agents.rescue import decision_messages
        steps = [StepRecord(n, "", "query_data", {}, "",
                            {"content": {"truncated": n == 2, "rows": [[1]]}}, True)
                 for n in (1, 2, 3)]
        state = SimpleNamespace(steps=steps, inventory="")
        task = SimpleNamespace(question="What is the total?")
        final = decision_messages(task, state, "", 1, 1)[-1].content
        self.assertIn("source_step from [3]", final)
        self.assertIn("missing_evidence", final)
        self.assertNotIn("Final step", decision_messages(task, state, "", 1, 2)[-1].content)
