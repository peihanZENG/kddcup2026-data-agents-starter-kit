from data_agent_baseline.agents.model import ScriptedModelAdapter
from data_agent_baseline.agents.prompt import build_observation_prompt
from data_agent_baseline.agents.react import ReActAgent, parse_model_step
from data_agent_baseline.benchmark.schema import PublicTask, TaskRecord
from data_agent_baseline.tools.registry import create_default_tool_registry
from test_catalog import ContextFixture


class LongTableTest(ContextFixture):
    def setUp(self):
        super().setUp()
        self.task = PublicTask(TaskRecord("task_1", "easy", "List all orders in zone 2."),
                               self.task.assets)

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

    def test_strict_json(self):
        raw = '{"action":"list_context","action_input":{}}'
        with self.assertRaises(ValueError):
            parse_model_step(raw + "}")
        with self.assertRaises(ValueError):
            parse_model_step(raw + raw)

    def test_agreement(self):
        (self.root / "orders.csv").write_text(
            "order_id,zone\n" + "".join(f"{i},2\n" for i in range(70))
        )
        first = '{"action":"query_data","action_input":{"sql":"SELECT order_id,zone FROM orders WHERE zone=2"}}'
        second = first.replace("zone=2", "zone=2 ORDER BY order_id DESC")
        result = ReActAgent(model=ScriptedModelAdapter([first, second]),
                            tools=create_default_tool_registry()).run(self.task)
        self.assertTrue(result.succeeded)
        self.assertEqual(result.steps[-1].observation["source_steps"], [1, 2])
        self.assertEqual(result.answer.rows, [[str(i)] for i in range(70)])
        from data_agent_baseline.agents.enumeration import agreed_records
        self.assertIsNone(agreed_records("List all orders and their dates.", result.steps[:-1]))
        self.assertIsNone(agreed_records(self.task.question, [result.steps[0]] * 2))
        result.steps[0].observation["content"]["rows"][0][0] = "different"
        self.assertIsNone(agreed_records(self.task.question, result.steps[:-1]))
