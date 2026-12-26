"""Unit test invoice_status_service — fixture dari SKENARIO A–D.

Data aktual tidak tersedia; pengujian perilaku service terhadap
kondisi kunci yang dinyatakan skenario. Ini bukan pengganti
verifikasi end-to-end dengan data live, tetapi mengunci perilaku.
"""
from datetime import date, timedelta
import pytest
from src.services import invoice_status_service as iss


def test_lunas_when_outstanding_zero():
    assert iss.compute_invoice_status(
        outstanding=0, amount_paid=0, due_date=None,
        evaluation_date=date(2026, 9, 29),
        next_invoice_exists=False,
    ) == iss.STATUS_LUNAS


def test_belum_lunas_when_no_due():
    assert iss.compute_invoice_status(
        outstanding=500_000, amount_paid=0, due_date=None,
        evaluation_date=date(2026, 9, 29),
        next_invoice_exists=False,
    ) == iss.STATUS_BELUM_LUNAS


def test_lancar_before_due():
    today = date(2026, 10, 14)
    assert iss.compute_invoice_status(
        outstanding=1_000_000, amount_paid=0,
        due_date=today + timedelta(days=7),
        evaluation_date=today,
        next_invoice_exists=False,
    ) == iss.STATUS_LANCAR


def test_jatuh_tempo_day_of_due():
    today = date(2026, 9, 29)
    assert iss.compute_invoice_status(
        outstanding=1_000_000, amount_paid=0,
        due_date=today,
        evaluation_date=today,
        next_invoice_exists=False,
    ) == iss.STATUS_JATUH_TEMPO


def test_jatuh_tempo_within_window():
    today = date(2026, 9, 29)
    assert iss.compute_invoice_status(
        outstanding=1_000_000, amount_paid=0,
        due_date=today - timedelta(days=2),
        evaluation_date=today,
        next_invoice_exists=False,
    ) == iss.STATUS_JATUH_TEMPO


def test_peringatan_3_hari():
    today = date(2026, 10, 31)
    assert iss.compute_invoice_status(
        outstanding=1_000_000, amount_paid=0,
        due_date=today - timedelta(days=5),
        evaluation_date=today,
        next_invoice_exists=False,   # belum ada invoice berikutnya
    ) == iss.STATUS_PERINGATAN_3_HARI


def test_cash_cpb_requires_no_payment_and_next_invoice():
    today = date(2026, 10, 31)
    assert iss.compute_invoice_status(
        outstanding=1_000_000, amount_paid=0,
        due_date=today - timedelta(days=5),
        evaluation_date=today,
        next_invoice_exists=True,
    ) == iss.STATUS_CASH_CPB


def test_peringatan_3_hari_when_payment_exists():
    today = date(2026, 10, 31)
    assert iss.compute_invoice_status(
        outstanding=1_000_000, amount_paid=100_000,
        due_date=today - timedelta(days=5),
        evaluation_date=today,
        next_invoice_exists=True,
    ) == iss.STATUS_PERINGATAN_3_HARI


def test_agent_status_rollup():
    assert iss.compute_agent_status([
        iss.STATUS_LANCAR, iss.STATUS_CASH_CPB, iss.STATUS_LUNAS,
    ]) == iss.STATUS_CASH_CPB
    assert iss.compute_agent_status([
        iss.STATUS_LANCAR, iss.STATUS_LUNAS,
    ]) == iss.STATUS_LANCAR