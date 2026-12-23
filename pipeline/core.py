"""Small, dependency-free reference implementation using SQLite."""
from __future__ import annotations

import csv
import datetime as dt
import json
import math
import re
import sqlite3
import uuid
from pathlib import Path

TYPES = {"text": "TEXT", "integer": "INTEGER", "real": "REAL",
         "boolean": "INTEGER", "date": "TEXT", "datetime": "TEXT"}
RESERVED = {"pipeline_runs", "pipeline_rejects"}

def ident(name):
    """SQL identifiers cannot be parameter-bound; validate and quote them."""
    if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name):
        raise ValueError(f"Invalid SQL identifier: {name!r}")
    if name.lower().startswith("sqlite_"):
        raise ValueError(f"Reserved SQL identifier: {name!r}")
    return '"' + name + '"'

def load_config(path):
    path = Path(path).resolve()
    with path.open(encoding="utf-8") as f:
        cfg = json.load(f)
    base = path.parent
    cfg["database"] = base / cfg["database"]
    cfg["source"]["path"] = base / cfg["source"]["path"]
    cfg.setdefault("views", {})
    for name, sql in cfg["views"].items():
        cfg["views"][name] = base / sql
    validate_config(cfg)
    return cfg

def validate_config(cfg):
    table = cfg["table"]
    names = [c["name"] for c in cfg["columns"]]
    if not names or len({n.lower() for n in names}) != len(names):
        raise ValueError("Column names must be nonempty and unique")
    pk = cfg["primary_key"]
    if not pk or len(pk) != len(set(pk)) or not set(pk) <= set(names):
        raise ValueError("primary_key must be a nonempty list of defined columns")
    for col in cfg["columns"]:
        ident(col["name"])
        if col["type"] not in TYPES:
            raise ValueError(f"Unsupported column type: {col['type']}")
    objects = [table, table + "__staging", *cfg.get("views", {})]
    for name in objects:
        ident(name)
    if len({n.lower() for n in objects}) != len(objects) or RESERVED & {n.lower() for n in objects}:
        raise ValueError("Table/view names conflict with pipeline objects")
    if cfg["source"]["format"] not in ("csv", "jsonl"):
        raise ValueError("source.format must be csv or jsonl")
    if cfg.get("load_mode", "upsert") not in ("upsert", "replace"):
        raise ValueError("load_mode must be upsert or replace")
    ratio = cfg.get("max_reject_ratio", 0.0)
    if not isinstance(ratio, (float, int)) or not 0 <= ratio <= 1:
        raise ValueError("max_reject_ratio must be between 0 and 1")

def connect(cfg):
    path = Path(cfg["database"])
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path, timeout=30)
    con.execute("PRAGMA foreign_keys = ON")
    return con

def utc_now():
    return dt.datetime.now(dt.timezone.utc).isoformat()

def rows(source):
    with Path(source["path"]).open(encoding="utf-8-sig", newline="") as f:
        if source["format"] == "csv":
            reader = csv.DictReader(f)
            if not reader.fieldnames or len(reader.fieldnames) != len(set(reader.fieldnames)):
                raise ValueError("CSV requires unique headers")
            for line, row in enumerate(reader, 2):
                yield line, row
        else:
            for line, raw in enumerate(f, 1):
                if raw.strip():
                    try:
                        yield line, json.loads(raw)
                    except json.JSONDecodeError:
                        yield line, raw.rstrip("\n")

def convert(value, col, required):
    name, kind = col["name"], col["type"]
    if isinstance(value, str):
        value = value.strip()
    if value is None or value == "":
        if required:
            raise ValueError(f"{name}: missing required value")
        return None
    if isinstance(value, (dict, list)):
        raise ValueError(f"{name}: expected a scalar")
    if kind == "text":
        value = str(value)
    elif kind == "integer":
        if isinstance(value, bool) or not re.fullmatch(r"[+-]?\d+", str(value)):
            raise ValueError(f"{name}: expected integer")
        value = int(value)
        if not -(2**63) <= value < 2**63:
            raise ValueError(f"{name}: integer outside SQLite range")
    elif kind == "real":
        if isinstance(value, bool):
            raise ValueError(f"{name}: expected real number")
        value = float(value)
        if not math.isfinite(value):
            raise ValueError(f"{name}: non-finite number")
    elif kind == "boolean":
        parsed = str(value).lower()
        if parsed not in ("true", "false", "1", "0"):
            raise ValueError(f"{name}: expected boolean")
        value = int(parsed in ("true", "1"))
    elif kind == "date":
        value = dt.date.fromisoformat(str(value)).isoformat()
    elif kind == "datetime":
        parsed = dt.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            raise ValueError(f"{name}: datetime must include timezone")
        value = parsed.astimezone(dt.timezone.utc).isoformat()
    if "min" in col and value < col["min"]:
        raise ValueError(f"{name}: below minimum")
    if "max" in col and value > col["max"]:
        raise ValueError(f"{name}: above maximum")
    if "allowed" in col and value not in col["allowed"]:
        raise ValueError(f"{name}: value not allowed")
    return value

def normalize(row, cfg):
    if not isinstance(row, dict):
        raise ValueError("Record must be an object")
    names = {c["name"] for c in cfg["columns"]}
    if None in row or (cfg.get("strict_columns", True) and set(row) - names):
        raise ValueError("Unexpected input columns")
    result = []
    for col in cfg["columns"]:
        name = col["name"]
        required = name in cfg["primary_key"] or not col.get("nullable", True)
        result.append(convert(row.get(name), col, required))
    return result

def table_ddl(name, cfg):
    cols = []
    for c in cfg["columns"]:
        required = c["name"] in cfg["primary_key"] or not c.get("nullable", True)
        cols.append(f"{ident(c['name'])} {TYPES[c['type']]}" + (" NOT NULL" if required else ""))
    cols.append("PRIMARY KEY (" + ", ".join(map(ident, cfg["primary_key"])) + ")")
    return f"CREATE TABLE IF NOT EXISTS {ident(name)} ({', '.join(cols)})"

def check_schema(con, name, cfg):
    actual = [(r[1], r[2], r[3], r[5]) for r in con.execute(f"PRAGMA table_info({ident(name)})")]
    expected = [(c["name"], TYPES[c["type"]],
                 int(c["name"] in cfg["primary_key"] or not c.get("nullable", True)),
                 cfg["primary_key"].index(c["name"]) + 1 if c["name"] in cfg["primary_key"] else 0)
                for c in cfg["columns"]]
    if actual != expected:
        raise ValueError(f"Schema drift in {name}; explicit migration required")

def setup_audit(con):
    con.executescript("""
    CREATE TABLE IF NOT EXISTS pipeline_runs (
      run_id TEXT PRIMARY KEY, dataset TEXT NOT NULL, started_at TEXT NOT NULL,
      finished_at TEXT, status TEXT NOT NULL, source_rows INTEGER DEFAULT 0,
      accepted_rows INTEGER DEFAULT 0, rejected_rows INTEGER DEFAULT 0, error TEXT
    );
    CREATE TABLE IF NOT EXISTS pipeline_rejects (
      run_id TEXT NOT NULL REFERENCES pipeline_runs(run_id),
      source_record INTEGER NOT NULL, reason TEXT NOT NULL, payload TEXT,
      PRIMARY KEY (run_id, source_record)
    );
    """)

def run(cfg):
    validate_config(cfg)
    con = connect(cfg)
    run_id = str(uuid.uuid4())
    table = cfg["table"]
    stage = table + "__staging"
    accepted = rejected = total = 0
    rejects = []
    try:
        setup_audit(con)
        with con:
            con.execute("INSERT INTO pipeline_runs(run_id,dataset,started_at,status) VALUES (?,?,?,?)",
                        (run_id, table, utc_now(), "running"))
        try:
            con.execute("BEGIN IMMEDIATE")
            con.execute(table_ddl(table, cfg))
            check_schema(con, table, cfg)
            con.execute(f"DROP TABLE IF EXISTS {ident(stage)}")
            con.execute(table_ddl(stage, cfg))
            cols = [c["name"] for c in cfg["columns"]]
            col_sql = ", ".join(map(ident, cols))
            placeholders = ", ".join("?" for _ in cols)
            insert = f"INSERT INTO {ident(stage)} ({col_sql}) VALUES ({placeholders})"
            for line, raw in rows(cfg["source"]):
                total += 1
                try:
                    record = normalize(raw, cfg)
                    con.execute(insert, record)
                    accepted += 1
                except (ValueError, TypeError, OverflowError, sqlite3.IntegrityError) as exc:
                    rejected += 1
                    payload = json.dumps(raw, default=str) if cfg.get("store_rejected_payload", False) else None
                    rejects.append((run_id, line, str(exc), payload))
            if not accepted and not cfg.get("allow_empty", False):
                raise ValueError("No accepted records; refusing to modify warehouse")
            if total and rejected / total > cfg.get("max_reject_ratio", 0.0):
                raise ValueError("Reject ratio exceeds configured limit")
            if cfg.get("load_mode", "upsert") == "replace":
                con.execute(f"DELETE FROM {ident(table)}")
                con.execute(f"INSERT INTO {ident(table)} ({col_sql}) SELECT {col_sql} FROM {ident(stage)}")
            else:
                pk_sql = ", ".join(map(ident, cfg["primary_key"]))
                nonkeys = [c for c in cols if c not in cfg["primary_key"]]
                update = ", ".join(f"{ident(c)} = excluded.{ident(c)}" for c in nonkeys)
                action = "DO UPDATE SET " + update if update else "DO NOTHING"
                con.execute(f"INSERT INTO {ident(table)} ({col_sql}) SELECT {col_sql} "
                            f"FROM {ident(stage)} WHERE 1 ON CONFLICT ({pk_sql}) {action}")
            for name, path in cfg.get("views", {}).items():
                sql = Path(path).read_text(encoding="utf-8").strip().rstrip(";")
                con.execute(f"DROP VIEW IF EXISTS {ident(name)}")
                con.execute(f"CREATE VIEW {ident(name)} AS {sql}")
                con.execute(f"SELECT * FROM {ident(name)} LIMIT 0")  # verify references
            con.executemany("INSERT INTO pipeline_rejects VALUES (?,?,?,?)", rejects)
            con.execute("""UPDATE pipeline_runs SET status='success', finished_at=?, source_rows=?,
                           accepted_rows=?, rejected_rows=? WHERE run_id=?""",
                        (utc_now(), total, accepted, rejected, run_id))
            con.commit()
        except Exception as exc:
            con.rollback()
            with con:
                con.executemany("INSERT INTO pipeline_rejects VALUES (?,?,?,?)", rejects)
                con.execute("""UPDATE pipeline_runs SET status='failed', finished_at=?, source_rows=?,
                               accepted_rows=?, rejected_rows=?, error=? WHERE run_id=?""",
                            (utc_now(), total, accepted, rejected, str(exc), run_id))
            raise
        return {"run_id": run_id, "table": table, "source_rows": total,
                "accepted_rows": accepted, "rejected_rows": rejected, "status": "success"}
    finally:
        con.close()

def history(cfg):
    con = connect(cfg)
    try:
        setup_audit(con)
        con.row_factory = sqlite3.Row
        return [dict(row) for row in con.execute(
            "SELECT * FROM pipeline_runs WHERE dataset=? ORDER BY started_at DESC", (cfg["table"],))]
    finally:
        con.close()

def export_views(cfg, output):
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    con = connect(cfg)
    result = {}
    try:
        con.execute("BEGIN")  # consistent read snapshot across reports
        for name in cfg.get("views", {}):
            cursor = con.execute(f"SELECT * FROM {ident(name)}")
            path = output / (name + ".csv")
            temp = output / ("." + name + "." + uuid.uuid4().hex + ".tmp")
            try:
                with temp.open("w", newline="", encoding="utf-8") as f:
                    writer = csv.writer(f)
                    writer.writerow([d[0] for d in cursor.description])
                    writer.writerows(cursor)
                temp.replace(path)
            finally:
                temp.unlink(missing_ok=True)
            result[name] = str(path)
        return result
    finally:
        con.close()
