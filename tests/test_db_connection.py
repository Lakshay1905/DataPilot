"""Tests for database/connection: connectivity and read-only enforcement."""
import pytest
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from database.connection.engine import (
    get_app_engine,
    get_readonly_engine,
    check_connectivity,
)


def test_app_engine_connects():
    engine = get_app_engine()
    with engine.connect() as conn:
        assert conn.execute(text("SELECT 1")).scalar_one() == 1


def test_readonly_engine_connects():
    engine = get_readonly_engine()
    with engine.connect() as conn:
        assert conn.execute(text("SELECT 1")).scalar_one() == 1


def test_readonly_role_can_select_core_tables():
    engine = get_readonly_engine()
    with engine.connect() as conn:
        count = conn.execute(text("SELECT COUNT(*) FROM orders")).scalar_one()
        assert count > 0


def test_readonly_role_cannot_insert():
    engine = get_readonly_engine()
    with engine.connect() as conn:
        with pytest.raises(SQLAlchemyError):
            conn.execute(text(
                "INSERT INTO categories (category_id, category_name) VALUES (999, 'hack')"
            ))
            conn.commit()


def test_readonly_role_cannot_delete():
    engine = get_readonly_engine()
    with engine.connect() as conn:
        with pytest.raises(SQLAlchemyError):
            conn.execute(text("DELETE FROM orders WHERE order_id = 10248"))
            conn.commit()


def test_readonly_role_cannot_drop_table():
    engine = get_readonly_engine()
    with engine.connect() as conn:
        with pytest.raises(SQLAlchemyError):
            conn.execute(text("DROP TABLE orders"))
            conn.commit()


def test_check_connectivity_reports_both_roles_healthy():
    status = check_connectivity()
    assert status["app"] is True
    assert status["readonly"] is True
    assert status["error"] is None
