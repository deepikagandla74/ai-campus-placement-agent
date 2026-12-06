"""
Tests for transactional maintenance commands (Issue #1278).
"""
import os
import sqlite3
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from utils.transactional_maintenance import run_transactional_maintenance


def test_maintenance_rolls_back_partial_changes_on_failure():
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE items (id INTEGER PRIMARY KEY, name TEXT)")
    conn.commit()

    def step1(c):
        c.execute("INSERT INTO items (id, name) VALUES (1, 'first')")

    def step2_fails(c):
        raise RuntimeError("Simulated disk error during step 2")

    res = run_transactional_maintenance(conn, [("insert_first", step1), ("update_second", step2_fails)])
    assert res["success"] is False
    assert res["rolled_back"] is True
    assert res["failed_step"] == "update_second"

    rows = conn.execute("SELECT * FROM items").fetchall()
    assert rows == []
    conn.close()
