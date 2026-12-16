from unittest import TestCase

from data_agent_baseline.tools.evidence import Passage
from data_agent_baseline.tools.links import join_hints


class LinkTest(TestCase):
    def test_overlap(self):
        aliases = {"a.md": "a", "b.md": "b"}
        records = [{"source": s, "entity_id": i} for s in aliases for i in range(5)]
        self.assertIn("5 shared IDs", join_hints([], records, aliases, {}))
        self.assertEqual(join_hints([], records[:7], aliases, {}), "")

    def test_foreign_field(self):
        record = {"source": "items.md", "entity_id": "3", "foreign_id": "17"}
        passage = Passage("items.md", 9, "3", "17", "ID 3 refers to orders_id 17.")
        result = join_hints([passage], [record], {"items.md": "items"},
                            {"orders": ["id", "code"], "events": ["id"]})
        self.assertIn('items.foreign_id = orders."id"', result)
        self.assertNotIn("events", result)
