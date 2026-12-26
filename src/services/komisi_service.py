# /home/nitesane98/Documents/Sistadim-ERP/src/services/komisi_service.py
"""Commission service + business rules komisi.

Rule functions dipakai juga oleh sync layer (transform B).
Heavy imports lazy.
"""
from __future__ import annotations

from decimal import Decimal
from typing import Any

from src.services.validation import to_num

# ============================================================
# Business rules — komisi
# ============================================================

BASE = Decimal("750")
AMBIL_THRESHOLD = Decimal("10500")
KIRIM_THRESHOLD = Decimal("12000")


def _norm_mode(value: Any) -> str:
    return " ".join(str(value or "").strip().upper().split())


def _dec(value: Any) -> Decimal:
    if value in (None, ""):
        return Decimal("0")
    if isinstance(value, Decimal):
        return value
    try:
        return Decimal(str(to_num(value)))
    except (ValueError, TypeError):
        return Decimal("0")


def calculate_rate(mode: Any, price: Any) -> Decimal:
    """Rate per sak: AMBIL>=10.500 / KIRIM>=12.000 pakai BASE.

    Di bawah threshold: BASE - (threshold - harga) / 2.
    """
    p = _dec(price)
    m = _norm_mode(mode)
    threshold = AMBIL_THRESHOLD if m == "AMBIL" else KIRIM_THRESHOLD
    if p >= threshold:
        return BASE
    return BASE - (threshold - p) / Decimal("2")


def calculate_nominal(mode: Any, price: Any,
                      crystal: Any, shaved: Any) -> Decimal:
    return calculate_rate(mode, price) * (_dec(crystal) + _dec(shaved))


def calculate_balance(previous_balance: Decimal, debit: Decimal,
                      paid: Decimal) -> Decimal:
    return previous_balance + debit - paid


def fallback_debit(explicit_nominal: Any, rate: Any, price: Any,
                   crystal: Any, shaved: Any, mode: Any) -> Decimal:
    """Nominal komisi dari field O atau dihitung dari rate*harga."""
    if explicit_nominal not in (None, ""):
        return _dec(explicit_nominal)
    return calculate_nominal(mode, price, crystal, shaved)


def resolve_kredit(explicit_kredit: Any, running_receivable: Decimal,
                   balance: Decimal) -> Decimal:
    """Kolom Q (Komisi Cair) bila ada; jika tidak, saldo bila L == 0."""
    if explicit_kredit not in (None, ""):
        return _dec(explicit_kredit)
    if running_receivable == 0:
        return balance
    return Decimal("0")


# ============================================================
# Service class
# ============================================================

class CommissionService:
    """Komisi dibaca dari kolom fisik B; pencairan ditulis ke Komisi Cair."""

    def __init__(self, adapter=None):
        if adapter is None:
            from src.adapters.spreadsheet_b.transaksi import (
                BCommissionLedgerAdapter,
            )
            adapter = BCommissionLedgerAdapter()
        self.adapter = adapter

    def calculate_rate(self, mode, price):
        return float(calculate_rate(mode, price))

    def calculate_nominal(self, mode, price, crystal, shaved):
        return float(calculate_nominal(mode, price, crystal, shaved))

    def calculate(self, sheet_name, *, sub_agent=None):
        return self.adapter.calculate(sheet_name, sub_agent=sub_agent)

    def _amount(self, value) -> Decimal:
        try:
            amount = Decimal(str(value).replace(",", "").strip())
        except Exception:
            amount = Decimal("0")
        if amount <= 0:
            raise ValueError("amount wajib berupa angka lebih dari 0.")
        return amount

    def get_commission(self, record_id: str) -> dict[str, Any]:
        from src.adapters.spreadsheet_b.transaksi import dec, pick
        record_id = str(record_id or "").strip()
        if not record_id:
            raise ValueError("record_id wajib diisi (NAMA_SHEET:ROW_NUMBER).")
        sheet, row_number = self.adapter.parse_record_id(record_id)
        balance = Decimal("0")
        for row in self.adapter.rows(sheet):
            calc = self.adapter.calculate_row(row.data, balance)
            if row.row_number == row_number:
                return {
                    "record_id": record_id,
                    "sheet": row.sheet,
                    "agent": row.agent,
                    "sub_agent": row.sub_agent,
                    "row_number": row.row_number,
                    **calc,
                }
            balance = Decimal(str(calc["balance"]))
        raise KeyError(f"Record {record_id} tidak ditemukan.")

    def pay_commission(self, record_id: str, amount) -> dict[str, Any]:
        from src.adapters.spreadsheet_b.transaksi import (
            dec, pick, require_header,
        )
        record_id = str(record_id or "").strip()
        if not record_id:
            raise ValueError("record_id wajib diisi (NAMA_SHEET:ROW_NUMBER).")
        sheet, _ = self.adapter.parse_record_id(record_id)
        row = self.adapter.get_row(sheet, record_id)
        add = self._amount(amount)
        available = self._available_balance(sheet, row.row_number)
        if add > available:
            raise ValueError(
                "Pencairan komisi melebihi saldo komisi tersedia "
                f"(tersedia {available:g}, diminta {add:g})."
            )
        column = require_header(self.adapter.client, sheet, "Komisi Cair")
        current = dec(pick(row.data, "commission_paid"))
        new_total = current + add
        result = self.adapter.update_row(
            sheet, row.row_number, {column: float(new_total)}
        )
        return {
            "record_id": record_id,
            "sheet": sheet,
            "agent": row.agent,
            "sub_agent": row.sub_agent,
            "row_number": row.row_number,
            "commission_paid_previous": float(current),
            "amount": float(add),
            "commission_paid": float(new_total),
            "commission_balance": float(available - add),
            "updated": bool(result and result.get("updated")),
        }

    def _available_balance(self, sheet: str, row_number: int) -> Decimal:
        balance = Decimal("0")
        for row in self.adapter.rows(sheet):
            calc = self.adapter.calculate_row(row.data, balance)
            balance = Decimal(str(calc["balance"]))
            if row.row_number == row_number:
                return balance
        raise ValueError(
            f"Baris komisi {sheet}:{row_number} tidak ditemukan untuk cek saldo."
        )


__all__ = [
    "CommissionService",
    "BASE", "AMBIL_THRESHOLD", "KIRIM_THRESHOLD",
    "calculate_rate", "calculate_nominal", "calculate_balance",
    "fallback_debit", "resolve_kredit",
]