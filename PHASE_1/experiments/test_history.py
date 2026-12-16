from data_agent_baseline.agents.prompt import build_observation_prompt, summarize_steps
from data_agent_baseline.agents.runtime import StepRecord
from data_agent_baseline.tools.filesystem import read_doc_preview, read_csv_preview, read_json_preview
from test_catalog import ContextFixture


class PreviewTest(ContextFixture):
    def test_limits(self):
        self.assertTrue(read_csv_preview(self.task, "x.csv", max_rows=1)["truncated"])
        self.assertTrue(read_json_preview(self.task, "y.json", max_chars=4)["truncated"])
        (self.root / "knowledge.md").write_text("a" * 5000 + "\nUnique definition")
        result = read_doc_preview(self.task, "knowledge.md", query="unique")
        self.assertIn("L2: Unique", result["preview"])
        self.assertTrue(result["truncated"])

    def test_messages_leave_trace_unchanged(self):
        obs = {"content": {"columns": ["key"], "rows": [["a" * 6000]]}}
        step = StepRecord(1, "", "query_data", {}, "", obs, True)
        self.assertIn("truncated preview", build_observation_prompt(obs))
        self.assertIn("key", summarize_steps([step]))
        self.assertLess(len(summarize_steps([step])), 500)
        self.assertEqual(len(obs["content"]["rows"][0][0]), 6000)
