import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from data_agent_baseline.config import AppConfig, DatasetConfig, RunConfig
from data_agent_baseline.run.runner import run_benchmark
from evaluate import compare, report, summarize


class MetricsTest(unittest.TestCase):
    def test_unordered_values(self):
        gold = [("x",), ("2",), ("1",), ("2",)]
        other = [("renamed",)] + sorted(gold[1:])
        self.assertTrue(compare(other, gold)["unordered_values"])
        self.assertFalse(compare(other, gold)["unordered"])
        self.assertFalse(compare(other, gold)["values"])
        self.assertFalse(compare(other[:-1], gold)["unordered_values"])
        self.assertFalse(compare([("x", "y")], gold[:1])["unordered_values"])
        self.assertFalse(compare([], gold)["nonempty"])
        self.assertFalse(compare(gold[:1], gold)["nonempty"])
        self.assertTrue(compare(other, gold)["nonempty"])

    def test_order_and_duplicates(self):
        table = [("x",), ("2",), ("1",), ("2",)]
        self.assertTrue(compare(table, table)["exact"])
        self.assertFalse(compare(table, table[:-1])["unordered"])
        self.assertFalse(compare(table, [("y",)] + table[1:])["unordered"])
        self.assertTrue(compare(table, table[:1] + sorted(table[1:]))["unordered"])
        self.assertFalse(compare(table, table[:1] + sorted(table[1:]))["exact"])
        self.assertFalse(compare([], table)["values"])

    def test_serial_timeout_and_failure_denominator(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            task = root / "input/task_1"
            (task / "context").mkdir(parents=True)
            (task / "task.json").write_text(json.dumps({
                "task_id": "task_1", "difficulty": "easy", "question": "example",
            }))
            (root / "output/task_1").mkdir(parents=True)
            (root / "output/task_1/gold.csv").write_text("x\n1\n")
            config = AppConfig(dataset=DatasetConfig(root / "input"),
                               run=RunConfig(output_dir=root, max_workers=1))
            failure = dict(task_id="task_1", succeeded=False, steps=[], answer=None,
                           failure_reason="Task timed out after 600 seconds.")
            with patch("data_agent_baseline.run.runner._run_single_task_with_timeout",
                       return_value=failure) as run:
                output, _ = run_benchmark(config=config)
                run.assert_called_once_with(task_id="task_1", config=config)
            result = report(output, root, ["task_1"])
            self.assertEqual(result["summary"]["status"], {"timeout": 1})
            self.assertIsNone(result["summary"]["prompt_tokens"])
            self.assertEqual(result["summary"]["exact"], 0)
            row = result["tasks"][0]
            summary = summarize([row, dict(row, prompt_tokens=12, exact=True)])
            self.assertEqual(summary["n"], 2)
            self.assertEqual(summary["prompt_tokens_missing"], 1)
            self.assertEqual(summary["prompt_tokens"], 12)


if __name__ == "__main__":
    unittest.main()
