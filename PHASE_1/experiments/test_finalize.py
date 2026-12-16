import unittest

from data_agent_baseline.agents.finalize import finalize


def fixture(sql="SELECT DISTINCT x.item_id AS key FROM x", values=None):
    values = values or [["A10"], ["A2"]]
    observation = {"content": {"columns": ["key"], "rows": values, "truncated": False}}
    return {
        "succeeded": True, "answer": {"columns": ["code"], "rows": values},
        "steps": [
            {"action": "query_data", "step_index": 1, "action_input": {"sql": sql},
             "ok": True, "observation": observation},
            {"action": "answer", "action_input": {}},
        ],
    }


class FinalizeTest(unittest.TestCase):
    def test_restores_projection_and_stable_keys(self):
        original = fixture()
        result = finalize("List the items.", original)
        self.assertEqual(result["answer"], {"columns": ["item_id"], "rows": [["A2"], ["A10"]]})
        self.assertEqual(original["answer"]["rows"][0], ["A10"])
        self.assertIs(finalize("", result), result)

    def test_exceptions(self):
        for sql in ("SELECT count(*) AS key FROM x", "WITH k AS (SELECT 1) SELECT * FROM k",
                    "SELECT price * 2 AS key FROM x"):
            original = fixture(sql)
            self.assertIs(finalize("", original), original)
        for question in ("List in descending order", "Preserve original sequence"):
            original = fixture()
            self.assertEqual(finalize(question, original)["answer"]["rows"], original["answer"]["rows"])
        ordered = fixture("SELECT DISTINCT item_id AS key FROM x ORDER BY item_id DESC")
        self.assertIs(finalize("Use header code", ordered), ordered)
        self.assertFalse(finalize("", ordered)["normalization"]["sorted_ids"])
        empty = fixture(values=[[None]])
        self.assertIs(finalize("", empty), empty)

    def test_incomplete_or_ambiguous(self):
        trace = fixture()
        obs = trace["steps"][0]["observation"]["content"]
        obs["truncated"] = True
        self.assertIs(finalize("", trace), trace)
        obs.update(columns=["key", "other"], rows=[["A10", "A10"], ["A2", "A2"]], truncated=False)
        trace["steps"][0]["action_input"]["sql"] = "SELECT * FROM x"
        self.assertIs(finalize("", trace), trace)
        trace = fixture(values=[["A2"], ["A2"]])
        self.assertEqual(finalize("", trace)["answer"]["rows"], trace["answer"]["rows"])
