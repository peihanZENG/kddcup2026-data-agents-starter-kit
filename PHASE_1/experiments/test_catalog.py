import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from data_agent_baseline.benchmark.schema import PublicTask, TaskAssets, TaskRecord
from data_agent_baseline.tools.catalog import catalog


class ContextFixture(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "context"
        self.root.mkdir()
        self.task = PublicTask(TaskRecord("task_1", "easy", "Count the rows"),
                               TaskAssets(self.root.parent, self.root))
        (self.root / "x.csv").write_text("id,code\n1,001\n2,002\n")
        rows = [{"id": 1, "v": None}, {"id": 2, "v": 3}]
        (self.root / "y.json").write_text(json.dumps({"table": "y", "records": rows}))
        db = sqlite3.connect(self.root / "z.db")
        db.execute("CREATE TABLE things (id INTEGER, label TEXT)")
        db.executemany("INSERT INTO things VALUES (?,?)", [(1, "a"), (2, "b")])
        db.commit()
        db.close()


class CatalogTest(ContextFixture):
    def test_sources(self):
        (self.root / "bad.db").write_bytes(b"invalid database")
        (self.root.parent / "hidden.csv").write_text("private")
        result = catalog(self.task)
        self.assertIn('code="001"', result)
        self.assertNotIn("002", result)
        self.assertIn("JSON.records[] id=1, v=null", result)
        self.assertIn("SQLite things(id:INTEGER", result)
        self.assertNotIn("hidden", result)
        self.assertIn("inspect with tools", result)
