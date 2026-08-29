"""Tests for config/settings.py::DBConfig.dsn() — credential URL-encoding.

Regression coverage for a real bug hit during deployment: an unescaped
'@' in a password (e.g. "Lakshaym@2005", a perfectly reasonable password
choice) broke connection-string parsing, since the parser found the
password's '@' before the real user:password/host delimiter and treated
part of the password as the start of the hostname. Symptom was a
confusing "could not translate host name" error that looked like a DNS
problem but was actually a URL-encoding bug.
"""
from config.settings import DBConfig


def test_dsn_encodes_at_symbol_in_password():
    db = DBConfig(readonly_user="datapilot_readonly", readonly_password="Lakshaym@2005",
                  host="example.neon.tech", port=5432, name="neondb")
    dsn = db.dsn(readonly=True)
    assert "%40" in dsn  # '@' encoded
    assert "Lakshaym@2005" not in dsn  # raw '@' must not appear
    assert dsn.startswith("postgresql+psycopg2://datapilot_readonly:Lakshaym%402005@example.neon.tech")


def test_dsn_encodes_colon_in_password():
    db = DBConfig(readonly_user="datapilot_readonly", readonly_password="pass:word",
                  host="localhost", port=5432, name="datapilot")
    dsn = db.dsn(readonly=True)
    assert "%3A" in dsn


def test_dsn_encodes_slash_in_password():
    db = DBConfig(readonly_user="datapilot_readonly", readonly_password="pa/ss",
                  host="localhost", port=5432, name="datapilot")
    dsn = db.dsn(readonly=True)
    assert "%2F" in dsn


def test_dsn_plain_password_unaffected():
    db = DBConfig(readonly_user="datapilot_readonly", readonly_password="datapilot_ro_pw",
                  host="localhost", port=5432, name="datapilot")
    dsn = db.dsn(readonly=True)
    assert dsn == "postgresql+psycopg2://datapilot_readonly:datapilot_ro_pw@localhost:5432/datapilot?sslmode=prefer"


def test_dsn_uses_app_credentials_when_not_readonly():
    db = DBConfig(app_user="datapilot_app", app_password="app@pw",
                  readonly_user="datapilot_readonly", readonly_password="ro_pw",
                  host="localhost", port=5432, name="datapilot")
    dsn = db.dsn(readonly=False)
    assert "datapilot_app" in dsn
    assert "app%40pw" in dsn
    assert "datapilot_readonly" not in dsn


def test_dsn_includes_sslmode():
    db = DBConfig(readonly_user="u", readonly_password="p", host="h", port=5432,
                  name="d", sslmode="require")
    dsn = db.dsn(readonly=True)
    assert dsn.endswith("?sslmode=require")
