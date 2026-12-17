import unittest

import duckdb

from data_agent_baseline.tools.query import query_data, relations
from test_catalog import ContextFixture


class QueryTest(ContextFixture):
    def test_undefined_unit_price(self):
        src = "(VALUES (10, 0), (12, 3), (50, 2)) AS sales(price, amount)"
        result = query_data(self.task, f"SELECT price FROM {src} WHERE price/amount > 5")
        self.assertEqual(result["rows"], [[50]])
        self.assertEqual(query_data(self.task, "SELECT 1/0, 0/0, 5/2")["rows"],
                         [[None, None, 2.5]])

    def test_join(self):
        (self.root / "x.csv").write_text("id,code\n1,001\n2,002\n2,002\n")
        sql = "SELECT code,v,label FROM x JOIN y USING(id) JOIN things USING(id) ORDER BY code"
        full = query_data(self.task, sql)
        self.assertEqual(full["rows"], [["001", None, "a"], ["002", 3, "b"], ["002", 3, "b"]])
        self.assertTrue(query_data(self.task, sql, 2)["truncated"])
        self.assertEqual(query_data(self.task, "SELECT count(*) FROM x")["rows"], [[3]])
        (self.root / "x.json").write_text('[{"foo": 1}]')
        self.assertIn("x_2=x.json", relations(self.task))
        self.assertEqual(query_data(self.task, "select * from x_2")["rows"], [[1]])

    def test_read_only(self):
        for sql in ("DELETE FROM x", "SELECT 1; SELECT 2"):
            with self.assertRaises(ValueError):
                query_data(self.task, sql)
        with self.assertRaises(duckdb.PermissionException):
            query_data(self.task, "SELECT * FROM read_csv_auto('pyproject.toml')")
