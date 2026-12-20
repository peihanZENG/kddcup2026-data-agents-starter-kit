from types import SimpleNamespace

from test_catalog import ContextFixture

from data_agent_baseline.agents.guards import (
    anchored_facts,
    numeric_hint,
    ordering_risk,
    retry_hint,
)
from data_agent_baseline.agents.intent import conflict
from data_agent_baseline.agents.model import ScriptedModelAdapter
from data_agent_baseline.agents.react import ReActAgent
from data_agent_baseline.agents.runtime import StepRecord
from data_agent_baseline.agents.semantics import review
from data_agent_baseline.benchmark.schema import PublicTask, TaskRecord
from data_agent_baseline.tools.query import query_data
from data_agent_baseline.tools.registry import create_default_tool_registry


class GuardTest(ContextFixture):
    def ask(self, question):
        return PublicTask(TaskRecord("task_1", "easy", question), self.task.assets)

    def test_order_and_codes(self):
        self.assertTrue(ordering_risk(["-2", "-11", "8.5", "20", ""]))
        for data in (["003", "10"], ["4", "N/A", "20"], ["1", "3"], [], ["9", "9"]):
            self.assertFalse(ordering_risk(data))
        (self.root / "sensors.csv").write_text("serial,load\n8,8\n12,12\n")
        self.assertIn("sensors.load", numeric_hint(self.ask("Which has highest load?")))
        self.assertFalse(numeric_hint(self.ask("Highest serial?")))
        self.assertFalse(numeric_hint(self.ask("How many sensors?")))
        self.assertFalse(numeric_hint(self.ask("Highest speed?")))
        self.assertFalse(numeric_hint(self.ask("Highest load in lexical order?")))
        self.assertEqual(query_data(self.task, "select max(load) from sensors")["rows"], [["8"]])

    def doc(self, text, n=1):
        content = {"path": "notices.md", "preview": text}
        return StepRecord(n, "", "read_doc", {}, "", {"content": content}, True)

    def test_fact_provenance_and_conflict(self):
        question = 'Find the collection called "Green path".'
        step = self.doc("L14: Collection AB1234 is named Green Path.")
        self.assertIn("notices.md:14", anchored_facts(question, [step]))
        self.assertIn("AB1234", anchored_facts(question, [step]))
        self.assertFalse(anchored_facts("Find collections", [step]))
        self.assertFalse(anchored_facts(question, [self.doc("L1: AB1234 and AB4567 Green path")]))
        other = self.doc("L19: Green path is AB4567.", 2)
        self.assertIn("competing", anchored_facts(question, [step, other]))
        self.assertNotIn("AB1234", anchored_facts(question, [step, other]))

    def test_rescue_retains_a_read_and_resets_on_next_task(self):
        (self.root / "notices.md").write_text("Collection AB1234 is named Green Path.")
        (self.root / "knowledge.md").write_text("Look up the collection.")
        read = '{"action":"read_doc","action_input":{"path":"knowledge.md"}}'
        stop = '{"action":"missing_evidence","action_input":{"reason":"unspecified unit"}}'
        calls = []

        class RecordingModel(ScriptedModelAdapter):
            def complete(self, messages):
                calls.append("\n".join(m.content for m in messages))
                return super().complete(messages)

        model = RecordingModel([read.replace("knowledge", "notices")] + [read] * 8 + [stop, read])
        agent = ReActAgent(model=model, tools=create_default_tool_registry())
        agent.run(self.ask('Find the collection called "Green path".'))
        self.assertIn("Observed document mentions", calls[-1])
        self.assertIn("step 1", calls[-1])
        self.assertIn("AB1234", calls[-1])
        # Capture one new initial prompt without consuming the rest of a task.
        model._responses = ['{"action":"answer","action_input":{"columns":["n"],"rows":[[1]]}}']
        agent.run(self.ask("Count all entries."))
        self.assertNotIn("Observed document mentions", calls[-1])

    def test_bad_binding_is_grounded_in_physical_view(self):
        (self.root / "books.md").write_text("Record AB1234 is on file.")
        sql = "select x.id from x join books b on x.id=b.unseen"
        with self.assertRaises(ValueError) as err:
            query_data(self.task, sql)
        msg = str(err.exception)
        self.assertIn("Bound schema", msg)
        self.assertIn("books(id, source, entity_id", msg)
        failed = SimpleNamespace(ok=False, observation={"error": msg})
        self.assertFalse(retry_hint([failed]))
        self.assertIn("Repeated binding", retry_hint([failed, failed]))
        self.assertFalse(retry_hint([failed, self.doc("no ID")]))

    def test_truncation_is_not_sql_limit(self):
        step = SimpleNamespace(
            ok=True, action="query_data", observation={"content": {"truncated": True}}
        )
        self.assertIn("action_input.limit", retry_hint([step]))
        step.observation["content"]["truncated"] = False
        self.assertFalse(retry_hint([step]))

    def test_attribute_advice_needs_schema_and_no_explicit_id_request(self):
        sql = "SELECT Id FROM reviews"
        schema = {"reviews": ["Id", "Body", "stars"]}
        self.assertIn(
            "actual text", conflict("Which review has the most stars?", sql, ["Id"], schema)
        )
        self.assertFalse(conflict("Which review ID has the most stars?", sql, ["Id"], schema))
        self.assertFalse(conflict("Which review has the most stars?", sql, ["Id"], {}))

    def test_miscounted_list_is_advisory(self):
        data = {
            "columns": ["parcel_id", "region", "cost"],
            "rows": [[i, "A", 2] for i in range(60)],
            "truncated": False,
            "row_count": 60,
        }
        step = StepRecord(
            2,
            "",
            "query_data",
            {"sql": "select parcel_id,region,cost from parcels where cost=2"},
            "",
            {"content": data},
            True,
        )
        draft = {"columns": data["columns"], "rows": data["rows"] + [[80, "A", 2]]}
        text = review("List all parcels in zone A.", draft, [step])
        self.assertIn('"columns": ["parcel_id"]', text)
        self.assertNotIn('"columns":', review("List all parcels and costs.", draft, [step]))
        self.assertEqual(len(draft["rows"]), 61)
