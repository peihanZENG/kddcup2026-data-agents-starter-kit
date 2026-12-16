import unittest

from data_agent_baseline.agents.projection import project


class ProjectionTest(unittest.TestCase):
    def test_narrow_projection(self):
        t = {"succeeded": True, "answer": {
            "columns": ["station_name", "population"], "rows": [["A", 1], ["B", 1]],
        }}
        q = "Identify the population of each station in zone 2."
        r = project(q, t)
        self.assertEqual(r["answer"], {"columns": ["population"], "rows": [[1], [1]]})
        self.assertIs(project(q, r), r)
        for query in ("List the population and name of the station.",
                      "Give the population of the station and include the name.",
                      "Identify the population of the station. Also return its name.",
                      "Identify the population of the station along with its name.",
                      "List the area of each station."):
            self.assertIs(project(query, t), t)

    def test_filter_must_be_constant_and_requested_fields_must_exist(self):
        t = {"succeeded": True, "answer": {
            "columns": ["first_name", "last_name", "item_description", "price"],
            "rows": [["A", "B", "Red paint", 23]],
        }}
        q = "Write the full name of the buyer of red paint and include the price."
        self.assertEqual(project(q, t)["answer"]["rows"], [["A", "B", 23]])
        self.assertIs(project(q.replace("red", "blue"), t), t)
        self.assertIs(project(q.replace("price", "quantity"), t), t)
        t["answer"]["rows"].append(["C", "D", "Blue paint", 55])
        self.assertIs(project(q, t), t)

    def test_list_conjunction(self):
        t = {"succeeded": True, "answer": {
            "columns": ["given_name", "family_name", "item_description", "price"],
            "rows": [["Y", "Z", "Apples, Pears, Grapes", 21]],
        }}
        q = "Give the full name of the buyer of apples, pears and grapes and include the price."
        self.assertEqual(project(q, t)["answer"]["rows"], [["Y", "Z", 21]])
        self.assertIs(project(q.replace("pears", "mangos"), t), t)
