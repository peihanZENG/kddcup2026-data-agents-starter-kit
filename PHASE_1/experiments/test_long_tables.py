from data_agent_baseline.agents.model import ScriptedModelAdapter
from data_agent_baseline.agents.prompt import build_observation_prompt
from data_agent_baseline.agents.react import ReActAgent, parse_model_step
from data_agent_baseline.tools.registry import create_default_tool_registry
from test_catalog import ContextFixture


class LongTableTest(ContextFixture):
    def test_retained_rows(self):
        model = ScriptedModelAdapter([
            '{"action":"query_data","action_input":{"sql":"select i%7 as val from range(120) t(i)"}}',
            '{"action":"answer","action_input":{"source_step":1,"columns":["val"]}}',
        ])
        result = ReActAgent(model=model, tools=create_default_tool_registry()).run(self.task)
        obs = result.steps[0].observation
        self.assertEqual(result.answer.rows, [[i % 7] for i in range(120)])
        rendered = build_observation_prompt(obs)
        self.assertIn("sample_only", rendered)
        self.assertIn('"source_step":1', rendered)
        self.assertNotIn("[6]", rendered)
        self.assertEqual(len(obs["content"]["rows"]), 120)

    def test_overflow(self):
        model = ScriptedModelAdapter([
            '{"action":"query_data","action_input":{"sql":"select * from range(501)"}}',
            '{"action":"answer","action_input":{"source_step":1}}',
            '{"action":"answer","action_input":{"columns":["size"],"rows":[[501]]}}',
        ])
        result = ReActAgent(model=model, tools=create_default_tool_registry()).run(self.task)
        self.assertTrue(result.steps[0].observation["content"]["truncated"])
        self.assertFalse(result.steps[1].ok)
        self.assertNotIn("submit\":", build_observation_prompt(result.steps[0].observation))

    def test_single_extra_closing_brace(self):
        raw = '{"action":"list_context","action_input":{}}'
        self.assertEqual(parse_model_step(raw + "}").action, "list_context")
        with self.assertRaises(ValueError):
            parse_model_step(raw + raw)
