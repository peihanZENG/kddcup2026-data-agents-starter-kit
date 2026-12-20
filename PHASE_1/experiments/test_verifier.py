import json
from time import perf_counter

from test_catalog import ContextFixture
from test_verified import trace

from data_agent_baseline.agents.verifier import (
    backed,
    difference,
    inspect_candidate,
    projection,
    replay,
    valid_branch,
    verify_candidate,
)
from data_agent_baseline.benchmark.schema import PublicTask, TaskRecord


class Decisions:
    def __init__(self, *replies):
        self.replies = iter(replies)
        self.inputs = []

    def complete(self, messages):
        assert [m.role for m in messages] == ["system", "user"]
        data = json.loads(messages[1].content)
        self.inputs.append(data)
        reply = next(self.replies)
        if reply == "prefer_alt":
            return json.dumps({"choice": next(k for k in ["A", "B"] if "ORDER" in data[k]["sql"])})
        return json.dumps(reply) if isinstance(reply, dict) else reply


class VerifierTest(ContextFixture):
    def setUp(self):
        super().setUp()
        self.t = trace("SELECT id,code FROM x", ["id", "code"], [["1", "001"], ["2", "002"]])
        self.t["steps"][0]["raw_response"] = "Private previous reasoning"
        self.pick = {"choice": "project", "columns": ["code"]}
        self.test = {"choice": "test", "sql": "SELECT code FROM x ORDER BY code"}
        self.default = "List the codes only."

    def decide(self, *replies, q=None, policy="tree", budget=200):
        self.model = Decisions(*replies)
        task = PublicTask(TaskRecord("task_9", "easy", q or self.default), self.task.assets)
        return verify_candidate(task, self.t, self.model, policy, perf_counter() + budget)

    def test_off_and_explicit_id(self):
        self.assertIs(self.decide(policy="off"), self.t)
        self.assertEqual(self.decide(q="List IDs and codes")["answer"], self.t["answer"])
        self.assertFalse(self.model.inputs)
        self.assertIsNone(projection("Give the id and code", self.t["answer"], ["code"]))

    def test_independent_projection(self):
        self.default = "List the labels."
        r = self.decide(self.pick)
        self.assertNotIn("Private previous", str(self.model.inputs))
        self.assertEqual(r["answer"], {"columns": ["code"], "rows": [["001"], ["002"]]})
        self.assertEqual(r["answer"], replay(self.t["answer"], r["verification"]))

    def test_contradiction_and_blind_judge(self):
        self.default = "List the labels."
        r = self.decide(self.test, "prefer_alt")
        self.assertEqual(r["answer"]["rows"], [["001"], ["002"]])
        self.assertEqual(r["verification"]["calls"], 2)
        self.assertNotIn("candidate", self.model.inputs[-1])
        self.assertEqual(replay(self.t["answer"], r["verification"], False), self.t["answer"])
        self.assertEqual(
            self.decide(self.test, {"choice": "uncertain"})["answer"], self.t["answer"]
        )

    def test_check_only(self):
        r = self.decide(self.test, q="List the labels.", policy="check")
        self.assertEqual(r["verification"]["status"], "deferred")
        self.assertEqual(len(self.model.inputs), 1)
        self.assertEqual(r["answer"], self.t["answer"])

    def test_no_second_vote_on_identical_rows(self):
        r = self.decide(
            {"choice": "test", "sql": "SELECT id,code FROM x ORDER BY id DESC"}, q="Return labels."
        )
        self.assertEqual(r["verification"]["status"], "agreement")
        self.assertEqual(len(self.model.inputs), 1)

    def test_query_and_deadline_guards(self):
        for sql in ("SELECT 1", "DROP TABLE x", "SELECT * FROM x LIMIT 1", "SELECT * FROM unknown"):
            self.assertFalse(valid_branch(sql, ["x"]))
        for decision in (
            "garbage",
            {"choice": "project", "columns": ["other"]},
            {"choice": "test", "sql": "SELECT absent FROM x"},
            {"choice": "test", "sql": "SELECT * FROM x WHERE false"},
        ):
            self.assertEqual(self.decide(decision, q="Return labels.")["answer"], self.t["answer"])
        self.assertEqual(self.decide(q="Return labels.", budget=20)["answer"], self.t["answer"])
        self.assertFalse(self.model.inputs)

    def test_duplicate_multiplicity_and_field_owner(self):
        a = {"columns": ["name"], "rows": [["a"], ["a"]]}
        self.assertEqual(difference(a, {"rows": [["a"]]})["extra_rows"], 1)
        s = trace("SELECT name FROM x", ["name"], [[None]])
        self.assertTrue(inspect_candidate("List names", s, {"aa": ["name"], "bb": ["name"]}))
        self.assertFalse(inspect_candidate("List names", s, {"aa": ["name"]}))

    def test_no_mismatched_tuples(self):
        bad = {"columns": ["id", "code"], "rows": [["1", "002"], ["2", "001"]]}
        self.assertFalse(backed(bad, self.t["steps"][0]["observation"]["content"]))
        self.t["answer"] = bad
        r = self.decide(self.pick, q="Return labels.")
        self.assertEqual(r["verification"]["status"], "unsafe_projection")

    def test_protect_requested_measures(self):
        a = {"columns": ["zone", "count"], "rows": [["x", 4]]}
        self.assertIsNone(projection("Give frequencies by zone", a, ["zone"]))
        self.assertIsNone(projection("Report zone and count", a, ["count"]))
        self.assertIsNone(projection("List zones", a, ["zone", "zone"]))
