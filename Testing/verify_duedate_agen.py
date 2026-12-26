"""Verifikasi kolom `transaksi.agen.duedate` (INTEGER offset hari).

Menguji:
  1. Kolom `duedate` ada (INTEGER, nullable).
  2. View `v_ledger_b.jatuh_tempo_computed` menghormati override `duedate`.
  3. `set_duedate_hari` menyimpan nilai ke `transaksi.agen.duedate`.
  4. `set_duedate_hari(None)` mereset ke NULL.
  5. `_PGBridge._read` mengekspos `__agen_duedate` (int | None).
"""
from __future__ import annotations

from datetime import date, timedelta

import pytest
from sqlalchemy import text

from src.database.connection import pg_engine
from src.services.derive_worker import DeriveWorker


@pytest.fixture(scope="module")
def engine():
    return pg_engine


@pytest.fixture(scope="module")
def sample_agen(engine):
    with engine.connect() as conn:
        row = conn.execute(text("""
            SELECT a.nama_agen
              FROM transaksi.agen a
              JOIN transaksi.batch b ON b.nama_agen = a.nama_agen
             WHERE a.termin_hari IS NOT NULL
             ORDER BY a.nama_agen
             LIMIT 1
        """)).fetchone()
    if row is None:
        pytest.skip("Tidak ada agen dengan batch untuk diuji.")
    return str(row[0])


@pytest.fixture()
def clean_duedate(engine, sample_agen):
    with engine.begin() as conn:
        conn.execute(text(
            "UPDATE transaksi.agen SET duedate = NULL WHERE nama_agen = :a"
        ), {"a": sample_agen})
    yield
    with engine.begin() as conn:
        conn.execute(text(
            "UPDATE transaksi.agen SET duedate = NULL WHERE nama_agen = :a"
        ), {"a": sample_agen})


def test_column_exists(engine):
    with engine.connect() as conn:
        row = conn.execute(text("""
            SELECT data_type, is_nullable
              FROM information_schema.columns
             WHERE table_schema = 'transaksi'
               AND table_name   = 'agen'
               AND column_name  = 'duedate'
        """)).fetchone()
    assert row is not None, "Kolom transaksi.agen.duedate tidak ada."
    data_type, is_nullable = row
    assert data_type == "integer"
    assert is_nullable == "YES"


def test_set_duedate_persists(engine, sample_agen, clean_duedate):
    DeriveWorker(engine).set_duedate_hari(sample_agen, 21)
    with engine.connect() as conn:
        got = conn.execute(text(
            "SELECT duedate FROM transaksi.agen WHERE nama_agen = :a"
        ), {"a": sample_agen}).scalar()
    assert got == 21


def test_view_uses_duedate_override(engine, sample_agen, clean_duedate):
    DeriveWorker(engine).set_duedate_hari(sample_agen, 30)
    with engine.connect() as conn:
        rows = conn.execute(text("""
            SELECT b.tanggal_mulai, a.duedate, v.jatuh_tempo_computed
              FROM transaksi.v_ledger_b v
              JOIN transaksi.batch b ON b.batch_id = v.batch_id
              JOIN transaksi.agen  a ON a.nama_agen = b.nama_agen
             WHERE b.nama_agen = :a
             LIMIT 5
        """), {"a": sample_agen}).fetchall()
    assert rows
    for tm, dd, computed in rows:
        assert dd == 30
        assert computed == tm + timedelta(days=30)


def test_view_falls_back_to_termin_hari(engine, sample_agen, clean_duedate):
    DeriveWorker(engine).derive_agen(sample_agen, force=True)
    with engine.connect() as conn:
        rows = conn.execute(text("""
            SELECT b.tanggal_mulai, b.termin_hari, a.duedate,
                   v.jatuh_tempo_computed
              FROM transaksi.v_ledger_b v
              JOIN transaksi.batch b ON b.batch_id = v.batch_id
              JOIN transaksi.agen  a ON a.nama_agen = b.nama_agen
             WHERE b.nama_agen = :a
             LIMIT 5
        """), {"a": sample_agen}).fetchall()
    assert rows
    for tm, term, dd, computed in rows:
        assert dd is None
        assert computed == tm + timedelta(days=int(term))


def test_set_duedate_none_resets(engine, sample_agen, clean_duedate):
    DeriveWorker(engine).set_duedate_hari(sample_agen, 21)
    DeriveWorker(engine).set_duedate_hari(sample_agen, None)
    with engine.connect() as conn:
        got = conn.execute(text(
            "SELECT duedate FROM transaksi.agen WHERE nama_agen = :a"
        ), {"a": sample_agen}).scalar()
    assert got is None


def test_pg_bridge_exposes_agen_duedate(engine, sample_agen, clean_duedate):
    from src.adapters.spreadsheet_b.transaksi import _PGBridge

    DeriveWorker(engine).set_duedate_hari(sample_agen, 14)
    rows = _PGBridge(engine)._read(sample_agen, filters=None)
    assert rows
    assert all("__agen_duedate" in r for r in rows)
    for r in rows:
        assert r["__agen_duedate"] == 14