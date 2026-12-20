import json
from types import SimpleNamespace

from test_catalog import ContextFixture
from test_verified import trace

from data_agent_baseline.agents.integrity import challenge, incomplete_copy
from data_agent_baseline.agents.model import ScriptedModelAdapter
from data_agent_baseline.agents.projection import project
from data_agent_baseline.agents.react import ReActAgent, ReActAgentConfig
from data_agent_baseline.tools.registry import create_default_tool_registry


class IntegrityTest(ContextFixture):
    def run_agent(self, extra, *responses):
        return ReActAgent(
            model=ScriptedModelAdapter(list(responses)),
            tools=create_default_tool_registry(),
            config=ReActAgentConfig(1, extra),
        ).run(self.task)

    def test_exhausted_new_evidence(self):
        query = '{"action":"query_data","action_input":{"sql":"SELECT count(*) AS n FROM x"}}'
        cite = '{"action":"answer","action_input":{"source_step":2}}'
        result = self.run_agent(4, "invalid", query, cite)
        self.assertEqual(result.answer.rows, [[2]])
        self.assertEqual(len(result.steps), 3)
        self.assertFalse(self.run_agent(0, "invalid").succeeded)

    def test_cannot_reuse_or_sample(self):
        def q(sql):
            return json.dumps({"action": "query_data", "action_input": {"sql": sql}})

        result = self.run_agent(
            3,
            q("SELECT id FROM x"),
            q("SELECT id FROM x;"),
            q("SELECT * FROM x LIMIT 1"),
            '{"action":"answer","action_input":{"source_step":1}}',
        )
        self.assertFalse(result.succeeded)
        self.assertTrue(all(not s.ok for s in result.steps[1:]))

    def test_no_restart_after_success(self):
        r = self.run_agent(3, '{"action":"answer","action_input":{"columns":["n"],"rows":[[2]]}}')
        self.assertEqual(len(r.steps), 1)
        self.assertTrue(r.succeeded)

    def test_missing_duplicates(self):
        t = trace("SELECT item FROM logs WHERE active", ["item"], [["a"], ["a"], ["b"]])
        s = SimpleNamespace(**t["steps"][0])
        p = {"columns": ["item"], "rows": [["a"], ["b"]]}
        self.assertIn("Only 2", incomplete_copy("List items", p, s))
        self.assertFalse(incomplete_copy("List unique items", p, s))
        self.assertFalse(incomplete_copy("List items", dict(p, rows=[["x"]]), s))
        self.assertFalse(
            challenge("List items", p, [s, SimpleNamespace(action="review_answer")], {})
        )
        s.observation["content"]["truncated"] = True
        self.assertFalse(incomplete_copy("List items", p, s))

    def test_verified_subprojection(self):
        q = "Report their yield during March 2027."
        t = trace(
            "SELECT farm_id,month,yield FROM annual",
            ["farm_id", "month", "yield"],
            [[1, 3, 9], [2, 3, 4]],
        )
        t["answer"] = {"columns": ["farm_id", "yield"], "rows": [[2, 4], [1, 9]]}
        self.assertEqual(project(q, t)["answer"]["rows"], [[4], [9]])
        self.assertIs(project("Include farm_id. " + q, t), t)
        t["answer"]["rows"] = [[2, 9], [1, 4]]
        self.assertIs(project(q, t), t)

    def test_challenge(self):
        t = trace(
            "select category, sum(x) from places group by category",
            ["category", "total"],
            [["A", 2]],
        )
        s = SimpleNamespace(**t["steps"][0])
        self.assertIn("competing query", challenge("List type and sum", t["answer"], [s], {}))
