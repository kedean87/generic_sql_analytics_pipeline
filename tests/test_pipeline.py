import csv
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from pipeline.core import run, history, export_views, load_config

class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.base = Path(self.directory.name)
        self.source = self.base / "input.csv"
        self.sql = self.base / "view.sql"
        self.sql.write_text("SELECT COUNT(*) AS n, SUM(value) AS total FROM metrics")
        self.config = {
            "database": self.base / "test.sqlite", "table": "metrics",
            "source": {"format": "csv", "path": self.source},
            "primary_key": ["id"], "load_mode": "upsert",
            "max_reject_ratio": 0.5,
            "columns": [
                {"name": "id", "type": "integer"},
                {"name": "value", "type": "real", "nullable": False, "min": 0}
            ],
            "views": {"summary": self.sql}
        }
        self.source.write_text("id,value\n1,10\n2,20\n")

    def tearDown(self):
        self.directory.cleanup()

    def query(self, sql):
        with sqlite3.connect(self.config["database"]) as con:
            return con.execute(sql).fetchall()

    def test_idempotent_upsert_and_update(self):
        run(self.config)
        run(self.config)
        self.assertEqual(self.query("SELECT COUNT(*) FROM metrics"), [(2,)])
        self.source.write_text("id,value\n1,15\n3,30\n")
        run(self.config)
        self.assertEqual(self.query("SELECT * FROM metrics ORDER BY id"),
                         [(1, 15.0), (2, 20.0), (3, 30.0)])

    def test_reject_and_duplicate(self):
        self.source.write_text("id,value\n1,10\n2,20\n1,99\n3,-1\n")
        result = run(self.config)
        self.assertEqual(result["rejected_rows"], 2)
        self.assertEqual(self.query("SELECT COUNT(*) FROM pipeline_rejects"), [(2,)])
        self.assertEqual(self.query("SELECT value FROM metrics WHERE id=1"), [(10.0,)])
        self.assertEqual(self.query("SELECT COUNT(payload) FROM pipeline_rejects"), [(0,)])

    def test_failure_preserves_previous_data(self):
        run(self.config)
        self.source.write_text("id,value\n1,99\n2,-1\n3,-2\n")
        with self.assertRaisesRegex(ValueError, "Reject ratio"):
            run(self.config)
        self.assertEqual(self.query("SELECT SUM(value) FROM metrics"), [(30.0,)])
        self.assertEqual(history(self.config)[0]["status"], "failed")
        self.assertEqual(self.query("SELECT COUNT(*) FROM pipeline_rejects"), [(2,)])

    def test_invalid_view_rolls_back_load(self):
        run(self.config)
        self.source.write_text("id,value\n1,99\n")
        self.sql.write_text("SELECT * FROM missing_table")
        with self.assertRaises(sqlite3.OperationalError):
            run(self.config)
        self.assertEqual(self.query("SELECT total FROM summary"), [(30.0,)])

    def test_replace_and_empty_protection(self):
        run(self.config)
        self.config["load_mode"] = "replace"
        self.source.write_text("id,value\n3,100\n")
        run(self.config)
        self.assertEqual(self.query("SELECT * FROM metrics"), [(3, 100.0)])
        self.source.write_text("id,value\n")
        with self.assertRaisesRegex(ValueError, "No accepted"):
            run(self.config)
        self.assertEqual(self.query("SELECT * FROM metrics"), [(3, 100.0)])

    def test_schema_drift(self):
        run(self.config)
        self.config["columns"].append({"name": "extra", "type": "text"})
        with self.assertRaisesRegex(ValueError, "Schema drift"):
            run(self.config)

    def test_export(self):
        run(self.config)
        files = export_views(self.config, self.base / "reports")
        with Path(files["summary"]).open() as f:
            self.assertEqual(list(csv.DictReader(f)), [{"n": "2", "total": "30.0"}])

    def test_jsonl_composite_key_utc_and_types(self):
        self.source = self.base / "input.jsonl"
        self.source.write_text('\n'.join([
            '{"sensor":"A","time":"2026-01-01T01:00:00+01:00","reading":1.2,"online":true}',
            '{"sensor":"A","time":"2026-01-01T00:00:00Z","reading":9,"online":false}',
            '{"sensor":"B","time":"2026-01-01T00:00:00Z","reading":2,"online":false}'
        ]))
        self.config.update(table="sensor", source={"format":"jsonl","path":self.source},
                           primary_key=["sensor","time"], views={},
                           columns=[{"name":"sensor","type":"text"},
                                    {"name":"time","type":"datetime"},
                                    {"name":"reading","type":"real"},
                                    {"name":"online","type":"boolean"}])
        result = run(self.config)
        self.assertEqual(result["accepted_rows"], 2)
        self.assertEqual(result["rejected_rows"], 1)
        self.assertEqual(self.query("SELECT time,online FROM sensor ORDER BY sensor"),
                         [("2026-01-01T00:00:00+00:00",1),("2026-01-01T00:00:00+00:00",0)])

    def test_unsafe_identifier(self):
        self.config["table"] = "metrics; DROP TABLE metrics"
        with self.assertRaisesRegex(ValueError, "Invalid SQL identifier"):
            run(self.config)

if __name__ == "__main__":
    unittest.main()
