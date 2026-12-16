from unittest import TestCase

from data_agent_baseline.agents.runtime import StepRecord
from data_agent_baseline.agents.model import ScriptedModelAdapter
from data_agent_baseline.agents.react import ReActAgent
from data_agent_baseline.benchmark.schema import PublicTask, TaskRecord
from data_agent_baseline.tools.registry import create_default_tool_registry
from test_catalog import ContextFixture
from data_agent_baseline.agents.semantics import guidance, precision_fix, review, review_step


def query(sql, value):
    content = {"columns": ["value"], "rows": [[value]], "row_count": 1, "truncated": False}
    return StepRecord(1, "", "query_data", {"sql": sql}, "", {"content": content}, True)


class SemanticTest(TestCase):
    def test_ordinal_and_ratio(self):
        self.assertIn("inventory", guidance("Tally the color of the 2nd item."))
        self.assertNotIn("inventory", guidance("Tally the frequency of the 2nd item."))
        self.assertIn("multiplicative", guidance("How many times more than last year?"))
        self.assertNotIn("multiplicative", guidance("How many times did they win?"))
        self.assertIn("IS NOT NULL", guidance("What share has legal status?"))

    def test_rounding(self):
        original = query("SELECT AVG(price) FROM items", 12.345678)
        answer = {"columns": ["avg"], "rows": [["12.35"]]}
        self.assertEqual(precision_fix("Average price?", answer, [original])["rows"],
                         [[12.345678]])
        for q in ("Average price rounded to 2 decimals", "What price?"):
            self.assertIs(precision_fix(q, answer, [original]), answer)
        other = query("SELECT AVG(price) FROM items", 123.50)
        self.assertIs(precision_fix("Average?", answer, [other]), answer)

    def test_review_only_once(self):
        step = query("SELECT name, price FROM x ORDER BY price LIMIT 1", "abc")
        candidate = {"columns": ["name", "price"], "rows": [["abc", 12]]}
        question = "Which item has the lowest price?"
        warning = review(question, candidate, [step])
        self.assertIn("ranking", warning)
        audit = review_step(2, "", warning)
        self.assertFalse(review(question, candidate, [step, audit]))
        self.assertFalse(review("List the item and its lowest price", candidate, [step]))

    def test_scope(self):
        self.assertFalse(guidance("What is the city?"))
        self.assertNotIn("No ROUND", guidance("Average rounded to two decimals"))
        self.assertIn("No ROUND", guidance("Average price?"))
        self.assertIn("DOUBLE", review("Percentage sold?", {"columns": ["p"], "rows": [[22]]},
                                       [query("SELECT 100 * 2::FLOAT / 9", 22)]))

    def test_final_computation(self):
        recent = StepRecord(2, "", "execute_python", {}, "", {"ok": True}, True)
        steps = [query("SELECT count(*) FROM x", 3), recent]
        self.assertFalse(review("Percentage?", {"columns": ["p"], "rows": [[25]]}, steps))


class ReviewLoopTest(ContextFixture):
    def test_review_is_limited_and_logged(self):
        task = PublicTask(TaskRecord("task_1", "easy", "Which code has the lowest id?"),
                          self.task.assets)
        model = ScriptedModelAdapter([
            '{"action":"query_data","action_input":{"sql":"select * from x order by id limit 1"}}',
            '{"action":"answer","action_input":{"source_step":1}}',
            '{"action":"answer","action_input":{"source_step":1,"columns":["code"]}}',
        ])
        run = ReActAgent(model=model, tools=create_default_tool_registry()).run(task)
        self.assertEqual(run.steps[1].action, "review_answer")
        self.assertEqual(run.answer.rows, [["001"]])
