import unittest
from types import SimpleNamespace

from data_agent_baseline.agents.react import parse_model_step
from data_agent_baseline.agents.routing import recovery, route
from test_catalog import ContextFixture


class RoutingTest(ContextFixture):
    def test_route(self):
        self.assertIn("query_data", route(self.task))
        (self.root / "memo.md").write_text("text")
        self.assertIn("documents", route(self.task))

    def test_recovery(self):
        s = SimpleNamespace(action="read_csv", action_input={"path": "x.csv"}, ok=True)
        self.assertIn("Duplicate", recovery([s, s], 5))
        s.ok = False
        self.assertIn("Repeated errors", recovery([s, s], 4))
        self.assertIn("Final step", recovery([s], 1))
        step = parse_model_step('{"action":"execute_python","code":"print(1)"}')
        self.assertEqual(step.action_input, {"code": "print(1)"})
