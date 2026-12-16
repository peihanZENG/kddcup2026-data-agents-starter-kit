from data_agent_baseline.tools.evidence import keys
from data_agent_baseline.tools.query import query_data
from test_catalog import ContextFixture


class EvidenceTest(ContextFixture):
    def test_identifiers(self):
        self.assertEqual(keys("Case ID 07 on 2020-12-01, total 99."), ("07", None))
        self.assertEqual(keys("ID 22 linked to item_id 8. Corrected to item_id 9."), ("22", "9"))
        self.assertEqual(keys("Initial recognition on January 5th, 1999."), (None, None))
        self.assertEqual(keys("Registered as AB123 for reconstruction."), ("AB123", None))

    def test_groups_and_joins(self):
        (self.root / "a.md").write_text("ID 1 is red.\n\nID 1 scored 70.\nNo anchor.")
        (self.root / "b.md").write_text("ID 1 is blue.")
        data = query_data(self.task, "SELECT source,passage FROM doc_entities ORDER BY source")
        self.assertEqual(data["rows"], [["a.md", "ID 1 is red.\nID 1 scored 70."],
                                        ["b.md", "ID 1 is blue."]])
        hits = query_data(self.task, "SELECT code,line_no FROM x JOIN doc_lines ON id=entity_id "
                                     "WHERE passage LIKE '%70%'")
        self.assertEqual(hits["rows"], [["001", 3]])
        self.assertEqual(query_data(self.task, "SELECT count(*) FROM doc_lines")["rows"], [[4]])
