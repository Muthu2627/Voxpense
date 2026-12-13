"""Older databases are brought up to date on start-up without losing people or books."""

from sqlalchemy import inspect, text

from app import db as database


def _phone_only_database(tmp_path):
    """A database as made between 11 and 13 Dec 2026: `phone` NOT NULL and no `email`."""
    eng = database.make_engine(f"sqlite:///{tmp_path / 'old.db'}")
    database.Base.metadata.create_all(eng)
    with eng.begin() as conn:
        conn.execute(text("PRAGMA foreign_keys=OFF"))
        for name in ("otp_codes", "invites"):
            conn.execute(text(f"DROP TABLE {name}"))
        conn.execute(text("DROP TABLE users"))
        conn.execute(
            text(
                "CREATE TABLE users (id INTEGER PRIMARY KEY, phone VARCHAR(20) NOT NULL UNIQUE, name VARCHAR(60) NOT NULL, "
                "created_at DATETIME NOT NULL, last_login_at DATETIME)"
            )
        )
        conn.execute(
            text(
                "CREATE TABLE otp_codes (id INTEGER PRIMARY KEY, phone VARCHAR(20) NOT NULL, code_hash VARCHAR(64), "
                "verification_id VARCHAR(40), created_at DATETIME NOT NULL, expires_at DATETIME NOT NULL, "
                "attempts INTEGER NOT NULL DEFAULT 0, used_at DATETIME)"
            )
        )
        conn.execute(
            text(
                "CREATE TABLE invites (id INTEGER PRIMARY KEY, book_id INTEGER NOT NULL REFERENCES books(id), role VARCHAR(6) NOT NULL, "
                "phone VARCHAR(20), code VARCHAR(16) NOT NULL UNIQUE, invited_by INTEGER NOT NULL REFERENCES users(id), "
                "created_at DATETIME NOT NULL, expires_at DATETIME NOT NULL, closed_at DATETIME, uses INTEGER NOT NULL DEFAULT 0)"
            )
        )
        conn.execute(text("INSERT INTO users (id, phone, name, created_at) VALUES (7, '+919000000007', 'Paati', '2026-12-12 10:00:00')"))
        conn.execute(text("INSERT INTO books (id, name, owner_id, created_at) VALUES (3, 'Home', 7, '2026-12-12 10:00:00')"))
        conn.execute(
            text(
                "INSERT INTO invites (book_id, role, phone, code, invited_by, created_at, expires_at) "
                "VALUES (3, 'MEMBER', '+919000000008', 'ABCDEFGH', 7, '2026-12-12 10:00:00', '2026-12-19 10:00:00')"
            )
        )
    return eng


def test_phone_only_tables_are_rebuilt_with_rows_kept(tmp_path):
    eng = _phone_only_database(tmp_path)
    assert not {c["name"]: c for c in inspect(eng).get_columns("users")}["phone"]["nullable"]

    # the same two steps, in the same order, as create_tables()
    database._add_missing_columns(eng)
    database._relax_phone_columns(eng)

    columns = {t: {c["name"]: c for c in inspect(eng).get_columns(t)} for t in ("users", "otp_codes", "invites")}
    for t in columns:
        assert columns[t]["phone"]["nullable"], t
        assert "email" in columns[t], t
    with eng.begin() as conn:
        assert conn.execute(text("SELECT id, phone, name FROM users")).all() == [(7, "+919000000007", "Paati")]
        assert conn.execute(text("SELECT owner_id FROM books")).scalar() == 7
        assert conn.execute(text("SELECT phone, code FROM invites")).all() == [("+919000000008", "ABCDEFGH")]
        # an email-only person can now be added, which was the point
        conn.execute(text("INSERT INTO users (email, name, created_at) VALUES ('new@example.com', 'New', '2026-12-13 10:00:00')"))
        conn.execute(
            text("INSERT INTO otp_codes (email, code_hash, created_at, expires_at, attempts) VALUES ('new@example.com', 'x', '2026-12-13 10:00:00', '2026-12-13 10:10:00', 0)")
        )
    assert "users__new" not in inspect(eng).get_table_names()

    # running it again changes nothing
    database._add_missing_columns(eng)
    database._relax_phone_columns(eng)
    with eng.begin() as conn:
        assert conn.execute(text("SELECT count(*) FROM users")).scalar() == 2
