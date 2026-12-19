from data_agent_baseline.agents.model import ScriptedModelAdapter
from data_agent_baseline.agents.react import ReActAgent
from data_agent_baseline.tools.registry import create_default_tool_registry
from test_catalog import ContextFixture


class RescueTest(ContextFixture):
    def test_ordinal(self):
        from data_agent_baseline.agents.ordinal import ordinal_hint
        from data_agent_baseline.benchmark.schema import PublicTask, TaskRecord
        task = PublicTask(TaskRecord("task_1", "easy", "Find the 3rd line."), self.task.assets)
        sample = self.root / "lines.csv"
        sample.write_text("line_id,doc_id\n" + "".join(f"A_{i},A\n" for i in (1, 2, 10, 3)))
        self.assertIn("line_id = doc_id || '_3'", ordinal_hint(task))
        sample.write_text(sample.read_text() + "B_4,A\n")
        self.assertFalse(ordinal_hint(task))

    def test_explicit_format(self):
        from data_agent_baseline.tools.evidence import Passage
        from data_agent_baseline.tools.facts import attributes
        row = Passage("names.md", 1, "ABC", None,
                      "Operational status as Legal within the Vintage play environment.")
        self.assertEqual(attributes(row), {"format": "Vintage", "status": "Legal"})

    def simulate(self, *actions):
        (self.root / "records.md").write_text("Patient 123 was born in 2001.")
        read = '{"action":"read_doc","action_input":{"path":"records.md"}}'
        return ReActAgent(model=ScriptedModelAdapter([read] * 9 + list(actions)),
                          tools=create_default_tool_registry()).run(self.task)

    def test_verified_reference(self):
        result = self.simulate(
            '{"action":"query_data","action_input":{"sql":"SELECT id FROM x LIMIT 1"}}',
            '{"action":"query_data","action_input":{"sql":"SELECT count(*) as n FROM x"}}',
            '{"action":"answer","action_input":{"source_step":11,"rows":[[4]]}}',
            '{"action":"answer","action_input":{"source_step":11}}')
        self.assertEqual(result.answer.rows, [[2]])
        self.assertTrue(result.steps[9].ok)
        self.assertEqual(result.steps[9].action_input["limit"], 50)
        self.assertFalse(result.steps[11].ok)
        self.assertTrue(result.steps[-1].observation["rescue"])

    def test_preview_cannot_finish(self):
        result = self.simulate(
            '{"action":"query_data","action_input":{"sql":"select * from x limit 1"}}',
            '{"action":"answer","action_input":{"source_step":10}}',
            '{"action":"query_data","action_input":{"sql":"select * from x"}}',
            '{"action":"answer","action_input":{"source_step":12}}')
        self.assertFalse(result.steps[10].ok)
        self.assertIn("preview", result.steps[10].observation["error"])
        self.assertEqual(len(result.answer.rows), 2)

    def test_abstain(self):
        result = self.simulate(
            '{"action":"answer","action_input":{"source_step":1}}',
            '{"action":"missing_evidence","action_input":{"reason":"no code definition"}}')
        self.assertFalse(result.succeeded)
        self.assertTrue(result.failure_reason.startswith("Missing evidence:"))
        self.assertFalse(result.steps[9].ok)

    def test_overflow(self):
        result = self.simulate(
            '{"action":"query_data","action_input":{"sql":"SELECT x.id FROM x, range(300)"}}',
            '{"action":"answer","action_input":{"source_step":10}}',
            '{"action":"missing_evidence","action_input":{"reason":"no filter"}}')
        self.assertFalse(result.succeeded)
        self.assertFalse(result.steps[10].ok)
        self.assertIn("Incomplete result", result.steps[10].observation["error"])
