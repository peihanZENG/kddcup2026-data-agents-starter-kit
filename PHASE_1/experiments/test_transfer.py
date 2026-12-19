"""Negative controls for schema leakage and silent changes to correct answers."""
from types import SimpleNamespace
from unittest import TestCase

from data_agent_baseline.agents.intent import conflict, intent
from data_agent_baseline.agents.reconcile import percentage_projection, reconcile
from test_reconcile import query, trace


class TransferControls(TestCase):
    def test_missing_fields(self):
        q = "List names of schools in the district with math score above 50."
        note = intent(q, "dname=West, cname=Test, marks=51")
        self.assertNotIn("AvgScrMath", note)

    def test_no_invented_join(self):
        note = conflict("Total approved expenses", "SELECT SUM(amount) FROM budget", [])
        self.assertNotIn("link_to_budget", note)

    def test_any_status(self):
        q = "Count permits with any recorded legal status, including banned ones."
        self.assertFalse(conflict(q, "SELECT count(*) FROM x WHERE status IS NOT NULL", []))

    def test_no_silent_filter(self):
        q = SimpleNamespace(question="Count items of any color in boxes containing red or blue.")
        base = "SELECT count(*) FROM items WHERE box_id='x'"
        filt = " AND color IN ('red', 'blue')"
        t = trace([query(1, "SELECT count(*) FROM items JOIN boxes ON true WHERE true" + filt,
                         [[2]], ["n"]), query(2, base + filt, [[2]], ["n"]),
                   query(3, base, [[5]], ["n"])])
        self.assertIs(reconcile(q, t), t)

    def test_explicit_total(self):
        q = "What percentage of orders are paid? Return the total and paid figures too."
        t = trace([query(1, "SELECT n, total, 100 * n / total FROM t", [[3, 4, 75.0]],
                         ["paid_count", "total_orders", "percentage_paid"])])
        t["steps"].append({"action": "answer", "action_input": {"source_step": 1}})
        self.assertIs(percentage_projection(q, t), t)

    def test_alphabetical_order(self):
        self.assertFalse(conflict("List titles alphabetically.",
                                  "SELECT title FROM works ORDER BY title", ["title"]))

    def test_decimal_predicates(self):
        from data_agent_baseline.agents.intent import missing_bound
        from data_agent_baseline.agents.predicates import matching_field
        q = "Which depots have mean load above 7.50?"
        schema = {"bins": ["MeanLoad", "max_load", "code"]}
        base = "SELECT code FROM bins WHERE "
        for expr in ('CAST("MeanLoad" AS DOUBLE) > 7.5', '7.50 < MeanLoad'):
            self.assertFalse(missing_bound(q, base + expr, schema))
            self.assertEqual(matching_field(q, base + expr), "MeanLoad")
        for expr in ("max_load > 7.50", "MeanLoad >= 7.50", "MeanLoad > 75",
                     "false /* MeanLoad > 7.50 */", "note = 'MeanLoad > 7.50'",
                     "MeanLoad > 7.5 OR code=1",
                     "code IN (SELECT code FROM x WHERE MeanLoad > 7.5)"):
            self.assertIn("bins.MeanLoad", missing_bound(q, base + expr, schema))
        self.assertFalse(missing_bound(q, base + "true", {**schema, "a": ["MeanLoad"]}))
        self.assertFalse(missing_bound(q.replace("above", "not above"), base + "true", schema))

    def test_cross_domain_ownership(self):
        for entity, attr in (("pilot", "number"), ("locker", "code")):
            schema = {entity + "s": [attr], "visits": [attr]}
            q = f"What is the {attr} of the {entity}?"
            self.assertIn(f"{entity}s.{attr}", intent(q, "", schema))
            self.assertIn(f"{entity}s.{attr}", conflict(q, f"select {attr} from visits", [], schema))
            self.assertFalse(intent(q, "", {"visits": [attr]}))

    def test_renamed_entity_key(self):
        from data_agent_baseline.agents.projection import project
        q = "Report their velocity in June 2020."
        t = trace([query(1, "SELECT unit_id, velocity FROM x", [[1, 5]], ["unit_id", "velocity"])])
        t["steps"].append({"action": "answer", "action_input": {"source_step": 1}})
        self.assertEqual(project(q, t)["answer"]["rows"], [[5]])
        self.assertIs(project(q + " Include identifiers.", t), t)

    def test_nonempty_scope(self):
        for word in ("zone", "rank", "rating"):
            q = f"Among entries with a non-empty {word}, what share passed?"
            base = "SELECT count(*) FROM entries WHERE "
            self.assertIn("population", conflict(q, base + word + " = 'A'", []))
            for where in (word + " IS NOT NULL", word + " <> '' AND flag = 'A'",
                          "flag = 'A'", f"id IN (SELECT id FROM entries WHERE {word}='A')"):
                self.assertFalse(conflict(q, base + where, []))
            self.assertFalse(conflict(f"Count entries with {word} A", base + word + " = 'A'", []))

    def test_filter_key_is_not_an_output(self):
        from data_agent_baseline.agents.projection import project
        q = "For sensors at station id 14, report their voltage in July 2021."
        t = trace([query(1, "SELECT sensor_id, voltage FROM x", [[1, 6]], ["sensor_id", "voltage"])])
        t["steps"].append({"action": "answer", "action_input": {"source_step": 1}})
        self.assertEqual(project(q, t)["answer"]["rows"], [[6]])
        for prompt in ("Show sensor id. " + q, "Along with their keys, " + q,
                       "Give the date. " + q, "Provide identifiers. " + q):
            self.assertIs(project(prompt, t), t)

    def test_ungrouped_document(self):
        from data_agent_baseline.tools.evidence import Passage, evidence_hint
        from unittest.mock import patch
        row = Passage("notes.md", 3, None, None, "A new batch contains four items.")
        with patch("data_agent_baseline.tools.evidence.passages", return_value=[row]):
            hint = evidence_hint(None, {"notes.md": "notes"}, {})
        self.assertIn("doc_lines", hint)
        self.assertIn("empty", hint)
        self.assertNotIn("already extracted", hint)
