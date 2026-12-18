"""PostgreSQL: рядок підключення, налаштування, особливості справжнього сервера.

Тести без позначки працюють без сервера. Тести з needs_pg ідуть лише з
TOOLSPEC_TEST_PG_URL (див. conftest.py) і перевіряють те, що видно тільки на
справжньому PostgreSQL: дробові числа, кирилицю в пошуку, перепідключення.
Решта поведінки перевіряється на PostgreSQL тим, що фікстура services там
проганяє всі тести двічі.
"""

import pytest
from conftest import PG_URL, needs_pg, pg_schema

from toolspec.config import load_config, save_database_url
from toolspec.db import Database, DatabaseError, mask_url
from toolspec.services import build_services
from toolspec.services import db_setup

PG_EXAMPLE = "postgresql://neondb_owner:Secret123@ep-x-pooler.eu-central-1.aws.neon.tech/neondb?sslmode=require"


def _sqlite(tmp_path, name):
    return f"sqlite:///{(tmp_path / name).as_posix()}"


# --- без сервера -----------------------------------------------------------

def test_mask_url_hides_password():
    masked = mask_url(PG_EXAMPLE)
    assert "Secret123" not in masked
    assert masked.startswith("postgresql://neondb_owner:***@ep-x-pooler")
    assert "Secret123" not in db_setup.describe_url(PG_EXAMPLE)
    assert db_setup.describe_url(PG_EXAMPLE) == "PostgreSQL, ep-x-pooler.eu-central-1.aws.neon.tech"


def test_unknown_url_rejected_without_password_in_message():
    with pytest.raises(DatabaseError) as err:
        Database("mysql://u:Secret123@host/db")
    assert "Secret123" not in str(err.value)


def test_check_connection_requires_postgres_url(tmp_path):
    with pytest.raises(DatabaseError):
        db_setup.check_connection(_sqlite(tmp_path, "a.db"))


def test_percent_escaped_for_psycopg(tmp_path):
    db = Database(_sqlite(tmp_path, "a.db"))
    db.dialect = "postgresql"  # лише перевірка перетворення тексту, без з'єднання
    assert db._sql("SELECT 5 % 2, ? LIKE '%a'") == "SELECT 5 %% 2, %s LIKE '%%a'"
    db.dialect = "sqlite"
    db.close()


def test_new_computer_has_no_connection(tmp_path):
    """Без налаштувань рядок порожній, і app.py просить його вказати."""
    cfg = load_config(tmp_path)
    assert cfg.database_url == ""
    assert db_setup.describe_url(cfg.database_url) == "не задано"
    save_database_url(tmp_path, PG_EXAMPLE)
    assert load_config(tmp_path).database_url == PG_EXAMPLE


# --- на справжньому PostgreSQL ----------------------------------------------

@needs_pg
def test_pg_numbers_and_cyrillic_search(tmp_path):
    with pg_schema() as schema:
        svc = build_services(PG_URL, search_path=schema)
        try:
            admin = svc.auth.create_first_admin("admin", "Адмін", "admin123")
            item = svc.catalog.create_item(admin, "ОС-1", "Оснастка")
            rev = svc.catalog.current_revision(item.id)
            part = svc.parts.propose(admin, name="Гвинт")
            svc.spec.add_line(admin, rev.id, part_id=part.id, quantity=1.1,
                              unit_price_cents=150)
            line = svc.spec.list_lines(rev.id)[0]
            assert line.quantity == 1.1  # DOUBLE PRECISION, а не 4-байтний REAL
            assert svc.catalog.compute_price(item.id) == 165
            assert svc.catalog.list_items(text="оСнАсТ")[0].code == "ОС-1"  # LOWER з кирилицею
        finally:
            svc.close()


@needs_pg
def test_pg_reconnects_after_server_drops_connection(tmp_path):
    """Так поводиться Neon, коли сервер засинає після 5 хвилин простою."""
    import psycopg

    with pg_schema() as schema:
        svc = build_services(PG_URL, search_path=schema)
        try:
            admin = svc.auth.create_first_admin("admin", "Адмін", "admin123")
            pid = svc.repos.db.query_one("SELECT pg_backend_pid() AS p")["p"]
            with psycopg.connect(PG_URL, autocommit=True) as other:
                other.execute("SELECT pg_terminate_backend(%s)", (pid,))
            # Читання після обриву.
            assert svc.auth.login("admin", "admin123").id == admin.id
            # І транзакція після ще одного обриву (перевірка з'єднання на вході).
            pid = svc.repos.db.query_one("SELECT pg_backend_pid() AS p")["p"]
            with psycopg.connect(PG_URL, autocommit=True) as other:
                other.execute("SELECT pg_terminate_backend(%s)", (pid,))
            svc.catalog.create_item(admin, "Т-1", "Після обриву")
            assert [i.code for i in svc.catalog.list_items()] == ["Т-1"]
        finally:
            svc.close()


@needs_pg
def test_pg_check_connection_reports_state():
    info = db_setup.check_connection(PG_URL)
    assert info.startswith("PostgreSQL")


# --- схема ---------------------------------------------------------------------

def test_current_schema_runs_no_ddl(tmp_path, monkeypatch):
    """Обмежений користувач бази не може виконати CREATE навіть з IF NOT EXISTS,
    тому на актуальній базі create_schema не має робити жодного DDL."""
    from toolspec.db import open_database
    from toolspec.db.schema import create_schema

    repos = open_database(_sqlite(tmp_path, "a.db"))
    executed = []
    monkeypatch.setattr(repos.db, "execute", lambda sql, params=(): executed.append(sql))
    create_schema(repos.db)
    assert executed == []
    repos.db.close()


def test_newer_schema_refused(tmp_path):
    from toolspec.db import open_database

    url = _sqlite(tmp_path, "a.db")
    repos = open_database(url)
    repos.db.execute("UPDATE schema_info SET version = 99")
    repos.db.close()
    with pytest.raises(DatabaseError, match="новішу версію"):
        open_database(url)


@needs_pg
def test_pg_migration_v8():
    from test_edit_lock import check_migration_v8

    with pg_schema() as schema:
        check_migration_v8(PG_URL, schema)
