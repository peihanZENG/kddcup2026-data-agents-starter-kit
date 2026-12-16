from data_agent_baseline.agents.model import ScriptedModelAdapter
from data_agent_baseline.agents.prompt import query_observation
from data_agent_baseline.agents.react import ReActAgent
from data_agent_baseline.agents.runtime import StepRecord
from data_agent_baseline.agents.submission import resolve_answer
from data_agent_baseline.tools.registry import create_default_tool_registry
from test_catalog import ContextFixture


class SubmissionTest(ContextFixture):
    def test_adaptive_hint(self):
        obs = {"content": {"row_count": 1, "truncated": False}}
        self.assertIs(query_observation(obs, 1), obs)
        obs["content"]["row_count"] = 21
        self.assertEqual(query_observation(obs, 2)["source_step"], 2)
        obs["content"]["truncated"] = True
        self.assertIn("warning", query_observation(obs, 2))
        self.assertNotIn("source_step", query_observation(obs, 2))

    def test_references(self):
        data = dict(columns=["id", "v"], rows=[[2, None], [1, 3], [1, 3]],
                    row_count=3, truncated=False)
        source = StepRecord(1, "", "query_data", {}, "", {"content": data}, True)
        self.assertEqual(resolve_answer({"source_step": 1, "columns": ["v"]}, [source]),
                         {"columns": ["v"], "rows": [[None], [3], [3]]})
        for payload in ({"source_step": True}, {"source_step": 2},
                        {"source_step": 1, "columns": ["bad"]},
                        {"source_step": 1, "rows": []}):
            with self.assertRaises(ValueError):
                resolve_answer(payload, [source])
        data["truncated"] = True
        with self.assertRaises(ValueError):
            resolve_answer({"source_step": 1}, [source])

    def test_reattempt(self):
        model = ScriptedModelAdapter([
            '{"action":"query_data","action_input":{"sql":"select * from x","limit":1}}',
            '{"action":"answer","action_input":{"source_step":1}}',
            '{"action":"query_data","action_input":{"sql":"select * from x order by id"}}',
            '{"action":"answer","action_input":{"source_step":3,"columns":["code"]}}',
        ])
        result = ReActAgent(model=model, tools=create_default_tool_registry()).run(self.task)
        self.assertTrue(result.succeeded)
        self.assertFalse(result.steps[1].ok)
        self.assertEqual(result.answer.rows, [["001"], ["002"]])
