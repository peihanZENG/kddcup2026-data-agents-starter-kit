from unittest import TestCase

from data_agent_baseline.tools.evidence import Passage
from data_agent_baseline.tools.facts import attributes, extract


class FactTest(TestCase):
    def row(self, text, number=1, key="55"):
        return Passage("records.md", number, key, None, text)

    def test_revised_and_ambiguous(self):
        row = self.row("ID 55 stood 173 cm, later corrected to 171 cm. Weight 65 kilograms.")
        self.assertEqual(attributes(row), {"height_cm": "171", "weight_kg": "65"})
        self.assertNotIn("height_cm", attributes(self.row("Reports give 168 cm and 169 cm.")))
        row = self.row("ID 55 has part_id 2. Revised to part_id 3.")
        self.assertEqual(attributes(row)["foreign_id"], "3")

    def test_repeated_measures(self):
        rows = [self.row("Creatinine recorded at 1.2 mg/dL."),
                self.row("Creatinine recorded at 0.8 mg/dL.", 7),
                self.row("Born in June 1970.", 9)]
        facts, records = extract(rows)
        self.assertEqual(len(facts), 3)
        self.assertEqual([f[2] for f in facts], [1, 7, 9])
        self.assertNotIn("creatinine", records[0])
        self.assertEqual(records[0]["birth_year"], 1970)
        self.assertNotIn("creatinine", attributes(self.row("Creatinine unknown.")))

    def test_placeholder(self):
        row = self.row("The placeholder height is 0.0. Estimates suggest 178 cm.")
        self.assertNotIn("height_cm", attributes(row))
        row = self.row("Registry placeholder of 0.0 for height. A note says 164 centimeters.")
        self.assertNotIn("height_cm", attributes(row))

    def test_classification(self):
        row = self.row("Non-carcinogenic. Later corrected to positive.")
        self.assertEqual(attributes(row)["label"], "+")
        self.assertEqual(attributes(self.row("Not carcinogenic."))["label"], "-")
        self.assertEqual(attributes(self.row("Non-carcinogenic."))["label"], "-")
        self.assertEqual(attributes(self.row("Legal in the Classic format."))["format"], "Classic")
