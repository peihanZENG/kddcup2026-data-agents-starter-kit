import unittest
from test_catalog import ContextFixture
from types import SimpleNamespace

from data_agent_baseline.agents.rescue import decision_messages, validate
from data_agent_baseline.agents.runtime import StepRecord


class RecoveryControls(unittest.TestCase):
    def test_sample_is_for_discovery_only(self):
        for sql in ("SELECT * FROM inventory LIMIT 1", "SELECT * FROM stock OFFSET 1",
                    "SELECT * FROM stock FETCH FIRST 5 ROWS ONLY"):
            action = SimpleNamespace(action="query_data", action_input={"sql": sql})
            payload = validate(action, [], 0, "Identify products")
            self.assertEqual(payload["sql"], sql)
            self.assertLessEqual(payload["limit"], 50)
            step = StepRecord(1, "", "query_data", payload, "",
                              {"content": {"truncated": False, "rows": [[1]]}}, True)
            submit = SimpleNamespace(action="answer", action_input={"source_step": 1})
            with self.assertRaisesRegex(ValueError, "preview"):
                validate(submit, [step], 0, "Identify products")
            state = SimpleNamespace(steps=[step], inventory="")
            task = SimpleNamespace(question="Identify products")
            final = decision_messages(task, state, "", 0, 1)[-1].content
            self.assertIn("source_step from []", final)

    def test_complete_source_still_allowed(self):
        action = SimpleNamespace(action="query_data", action_input={"sql": "SELECT id FROM stock"})
        payload = validate(action, [], 0, "Identify products")
        step = StepRecord(1, "", "query_data", payload, "",
                          {"content": {"truncated": False, "rows": [[1]]}}, True)
        submit = SimpleNamespace(action="answer", action_input={"source_step": 1})
        self.assertEqual(validate(submit, [step], 0, "Identify products"), {"source_step": 1})

    def test_binding_error_suggests_discovery(self):
        step = StepRecord(1, "", "__error__", {}, "", {"error": "Binder Error: missing column"}, False)
        state = SimpleNamespace(steps=[step], inventory="")
        task = SimpleNamespace(question="Which suppliers?")
        feedback = decision_messages(task, state, "", 0, 3)[-1].content
        self.assertIn("LIMIT 1", feedback)
        self.assertIn("preview", feedback)


class WarningTest(ContextFixture):
    def test_advice_deduplicated_within_one_task(self):
        from data_agent_baseline.agents.model import ScriptedModelAdapter
        from data_agent_baseline.agents.react import ReActAgent
        from data_agent_baseline.benchmark.schema import PublicTask, TaskRecord
        from data_agent_baseline.tools.registry import create_default_tool_registry
        task = PublicTask(TaskRecord("task_1", "easy", "Total approved fees?"), self.task.assets)
        query = '{"action":"query_data","action_input":{"sql":"select sum(cast(id as integer)) as fee from x"}}'
        answer = '{"action":"answer","action_input":{"source_step":2}}'
        model = ScriptedModelAdapter([query, query, answer, answer] * 2)
        agent = ReActAgent(model=model, tools=create_default_tool_registry())
        for _ in range(2):
            result = agent.run(task)
            self.assertTrue(result.succeeded)
            self.assertIn("semantic_check", result.steps[0].observation)
            self.assertNotIn("semantic_check", result.steps[1].observation)
            self.assertEqual(result.steps[2].action, "review_answer")
