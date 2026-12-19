from unittest import TestCase

from data_agent_baseline.agents.intent import conflict, drift, intent


class IntentTest(TestCase):
    def test_carried_key_filter(self):
        from data_agent_baseline.agents.runtime import StepRecord
        data = {"columns": ["id"], "rows": [[2], [3]], "row_count": 2, "truncated": False}
        step = StepRecord(1, "", "query_data", {"sql": "SELECT id FROM x WHERE unit > 7"},
                          "", {"content": data}, True)
        q = "Customers who paid more than 7"
        current = {"row_count": 2, "truncated": False}
        self.assertFalse(drift(q, "WHERE x.id IN ('3','2')", [[2], [3]], current, [step]))
        for expr in ("otherId in (3,2)", "id in (2,4)", "id in (3)"):
            self.assertTrue(drift(q, expr, [[2], [3]], current, [step]))

    def test_precomputed_and_approved(self):
        from data_agent_baseline.agents.semantics import review
        from data_agent_baseline.agents.runtime import StepRecord
        q = "List schools in districts where average math score exceeds 530."
        sql = "SELECT sname FROM satscores WHERE AvgScrMath > 530"
        result = {"columns": ["sname"], "rows": [["A"]], "row_count": 1, "truncated": False}
        step = StepRecord(1, "", "query_data", {"sql": sql}, "", {"content": result}, True)
        self.assertFalse(review(q, result, [step]))
        self.assertTrue(conflict("Total approved expenses", "SELECT SUM(amount) FROM budget", []))

    def test_filter_provenance(self):
        from data_agent_baseline.agents.intent import missing_bound
        q = "List schools in districts where math score exceeds 530."
        schema = {"satscores": ["AvgScrMath", "AvgScrRead", "sname"]}
        sql = "select sname from satscores where "
        self.assertFalse(missing_bound(q, sql + "s.AvgScrMath > 530", schema))
        for expr in ("year = 530", "AvgScrMath >= 530", "AvgScrRead > 530",
                     "AvgScrMath > 5300", "note='AvgScrMath > 530'"):
            self.assertIn("AvgScrMath > 530", conflict(q, sql + expr, ["sname"], schema))
        bad = "SELECT b.category AS type, SUM(cost) FROM expense JOIN budget b ON true"
        self.assertTrue(conflict("Event type and total", bad, []))
        self.assertFalse(conflict("Event type and total", bad.replace("b.category", "e.type"), []))

    def test_population(self):
        q = "Number of objects with legal status?"
        self.assertFalse(conflict(q, "SELECT count(*) FROM t WHERE status IS NOT NULL", []))
        self.assertFalse(conflict(q, "SELECT count(*) FROM t WHERE lower(status)='legal'", []))
        q = "List schools in the district with score above 10."
        self.assertFalse(conflict(q, "SELECT AVG(s.AvgScrRead) FROM scores s", []))
        self.assertFalse(conflict(q, "SELECT name FROM scores WHERE AvgScrRead>10", []))
        q = "Total atoms with the element oxygen?"
        sql = "SELECT COUNT(*) FROM atom WHERE molecule_id IN (SELECT id FROM m WHERE element='o')"
        self.assertTrue(conflict(q, sql, []))
        self.assertFalse(conflict(q, "SELECT COUNT(*) FROM atom WHERE element='o'", []))

    def test_drift(self):
        from data_agent_baseline.agents.runtime import StepRecord
        result = {"truncated": False, "row_count": 2}
        self.assertIn("second", drift("time 0:00:10", "", [[0]], result, []))
        self.assertIn("exceeds", drift("items", "WHERE x", [[1]] * 3, result, []))
        self.assertFalse(drift("items", "WHERE x LIMIT 2", [[1]] * 3, result, []))
        steps = [StepRecord(1, "", "query_data", {"sql": "SELECT * FROM x WHERE score > 10"}, "", {}, True)]
        self.assertIn("threshold", drift("score above 10", "WHERE id", [], result, steps))
        self.assertFalse(drift("score above 10", "SELECT * FROM x WHERE score>10", [], result, steps))
        self.assertFalse(drift("score above 10", "WHERE id", [], result, []))

    def test_order_and_scope(self):
        sql = "SELECT title FROM items ORDER BY title"
        self.assertFalse(conflict("List titles.", sql, ["title"]))
        self.assertFalse(conflict("List titles in ascending order.", sql, ["title"]))
        self.assertFalse(conflict("List titles.", sql + " LIMIT 2", ["title"]))
        self.assertFalse(conflict("Which district?", "LOWER(s.cname) LIKE 'a'", []))
        self.assertFalse(conflict("Which district?", "LOWER(s.dname) LIKE 'a'", []))
        self.assertFalse(intent("Which item has the lowest total cost?", "cost=7"))
        self.assertIn("MIN(cost)", intent("Which item has the lowest cost?", "cost=7"))

    def test_own_actions(self):
        schema = {"posts": ["OwnerUserId"], "votes": ["UserId"]}
        question = "How many posts compared to their votes?"
        sql = "SELECT count(*) FROM posts JOIN votes ON votes.PostId=posts.id WHERE OwnerUserId=1"
        self.assertIn("votes.UserId", intent(question, "", schema))
        self.assertIn("votes.UserId", conflict(question, sql, ["ratio"], schema))
        self.assertFalse(conflict(question, sql + " AND votes.UserId=1", ["ratio"], schema))
        self.assertFalse(intent("How many votes received on their posts?", "", schema))
        self.assertFalse(intent(question, "", {"posts": ["OwnerUserId"]}))

    def test_grain(self):
        self.assertTrue(conflict("Average bonds per atom?",
                                 "count(bond_id) where a=atom_id2 or a=atom_id", ["mean"]))
        self.assertFalse(conflict("Average bonds per atom?",
                                  "count(distinct bond_id) where a=atom_id2 or a=atom_id", ["mean"]))
        self.assertFalse(conflict("District where scores exceed 2", "cname ILIKE 'A%'", ["name"]))
        self.assertFalse(conflict("District or county", "cname ILIKE 'A%'", ["name"]))

    def test_field(self):
        self.assertTrue(conflict("What is the comment?", "select Id,Text from comments", ["Id"]))
        self.assertFalse(conflict("What is the comment ID?", "select Id,Text from comments", ["Id"]))
        self.assertIn("whole seconds", intent("Who ran 0:02:10?", 'time="2:10.432"'))
        self.assertFalse(intent("Who ran 0:02:10?", "time=100"))
        self.assertFalse(intent("List all animals sorted by weight.", ""))
        self.assertIn("input order", intent("List the full names of winners.", ""))
