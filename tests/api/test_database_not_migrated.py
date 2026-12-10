"""
A database whose tables are missing (a fresh install that skipped the migration step) must answer a clear 503 the web UI can translate, not a bare 500.

This is the first thing that goes wrong on a new server (the deployment guide's rehearsal hit it):
the page loads, and every sign-in or registration then returned "500 Internal Server Error" with a traceback in the terminal that looks like a bug in the app.
"""

import logging
from contextlib import contextmanager

import pytest
import sqlalchemy as sa

from tests.helpers import auth, make_admin


@contextmanager
def without_table(control_engine, table: str):
    """The control database as it is before `alembic upgrade head` ran: the table is simply not there.
    Put back afterwards for the tests that follow."""
    with control_engine.begin() as conn:
        conn.execute(sa.text(f"ALTER TABLE {table} RENAME TO {table}_hidden"))
    try:
        yield
    finally:
        with control_engine.begin() as conn:
            conn.execute(sa.text(f"ALTER TABLE {table}_hidden RENAME TO {table}"))


def test_a_missing_control_table_gives_a_503_with_a_reason_not_a_500(client, control_engine, caplog):
    with without_table(control_engine, "users"), caplog.at_level(logging.ERROR):
        resp = client.post("/api/auth/login", json={"username": "ghost", "password": "whatever-it-is"})
    assert resp.status_code == 503
    assert resp.json()["detail"]["reason"] == "database_not_migrated"
    assert "alembic -c alembic_control.ini upgrade head" in caplog.text


def test_the_log_never_holds_what_the_person_typed(client, control_engine, caplog):
    with without_table(control_engine, "users"), caplog.at_level(logging.ERROR):
        client.post("/api/auth/login", json={"username": "secret-username-xyz", "password": "secret-password-xyz"})
    assert "secret-username-xyz" not in caplog.text and "secret-password-xyz" not in caplog.text


def test_the_app_works_normally_once_the_table_is_back(client, control_engine):
    with without_table(control_engine, "users"):
        pass
    token = make_admin(client)
    assert client.get("/api/telegram/status", headers=auth(token)).status_code == 200


def test_another_database_error_is_still_an_ordinary_500(client, monkeypatch):
    """Only 'undefined table' is turned into the 503: any other ProgrammingError is a real bug and must not be hidden behind a friendly message."""
    from fastapi.testclient import TestClient
    from sqlalchemy.exc import ProgrammingError

    from api.server import app
    import control_db.queries as cq

    def broken(conn, username):
        raise ProgrammingError("SELECT 1", {}, Exception("syntax error"))

    monkeypatch.setattr(cq, "get_user_by_username", broken)
    with TestClient(app, raise_server_exceptions=False) as c:
        resp = c.post("/api/auth/login", json={"username": "x", "password": "long-enough-password"})
    assert resp.status_code == 500