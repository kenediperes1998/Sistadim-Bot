"""Service status invoice — pengganti CASE bisnis di view v_ledger_b.

[FIX-GAP-P0-7] Menambahkan status BUKAN_INVOICE dan LEBIH_BAYAR
sesuai audit D6.

Aturan eksplisit (tanpa magic string di konsumen):
    BUKAN_INVOICE        total_invoice <= toleransi (belum ada invoice)
    LEBIH_BAYAR          outstanding < -toleransi (overpaid)
    LUNAS                outstanding <= toleransi
    BELUM_LUNAS          outstanding > toleransi dan due_date NULL
    LANCAR               outstanding > toleransi dan today < due
    JATUH_TEMPO          outstanding > toleransi dan due <= today < due+3
    PERINGATAN_3_HARI    today >= due+3 dan (amount_paid > toleransi
                         atau NOT next_invoice_exists)
    CASH_CPB             today >= due+3 dan amount_paid <= toleransi
                         dan next_invoice_exists
"""
from __future__ import annotations

from datetime import date
from typing import Iterable

# ---------------- Status constants (single source of truth) ----------------
STATUS_BUKAN_INVOICE     = "BUKAN_INVOICE"
STATUS_LUNAS             = "LUNAS"
STATUS_LEBIH_BAYAR       = "LEBIH_BAYAR"
STATUS_BELUM_LUNAS       = "BELUM_LUNAS"
STATUS_LANCAR            = "LANCAR"
STATUS_JATUH_TEMPO       = "JATUH_TEMPO"
STATUS_PERINGATAN_3_HARI = "PERINGATAN_3_HARI"
STATUS_CASH_CPB          = "CASH_CPB"

# Prioritas agregat (terberat → teringan) — sesuai audit D6.
PRIORITAS_STATUS: tuple[str, ...] = (
    STATUS_BUKAN_INVOICE,
    STATUS_LUNAS,
    STATUS_LEBIH_BAYAR,
    STATUS_JATUH_TEMPO,
    STATUS_PERINGATAN_3_HARI,
    STATUS_CASH_CPB,
    STATUS_LANCAR,
    STATUS_BELUM_LUNAS,
)

# Toleransi nominal (Rp1). Sama dengan _AMOUNT_EPSILON di invoice_service.
AMOUNT_TOLERANCE = 1.0
# Batas window "jatuh tempo" — data-driven dari Perintah.txt R3.
JATUH_TEMPO_WINDOW_DAYS = 3


# ---------------- Primitif ----------------
def status_pelunasan(outstanding: float) -> str:
    """Status pelunasan independen (dipakai terpisah dari status umur)."""
    if float(outstanding or 0) <= AMOUNT_TOLERANCE:
        return STATUS_LUNAS
    return STATUS_BELUM_LUNAS


def compute_invoice_status(
    *,
    total_invoice: float,
    outstanding: float,
    amount_paid: float,
    due_date: date | None,
    evaluation_date: date,
    next_invoice_exists: bool,
) -> str:
    """Tentukan status SATU invoice pada tanggal evaluasi.

    [FIX-GAP-P0-7] Signature baru: `total_invoice` wajib dikirim.
    Caller harus mengirim `batch_summary.total_invoice`.
    """
    total = float(total_invoice or 0.0)
    out_ = float(outstanding or 0.0)
    paid = float(amount_paid or 0.0)

    # BUKAN_INVOICE: belum ada invoice terbit (total <= toleransi)
    if total <= AMOUNT_TOLERANCE:
        return STATUS_BUKAN_INVOICE

    # LEBIH_BAYAR: overpaid (outstanding negatif)
    if out_ < -AMOUNT_TOLERANCE:
        return STATUS_LEBIH_BAYAR

    # LUNAS: sisa tagihan <= toleransi
    if out_ <= AMOUNT_TOLERANCE:
        return STATUS_LUNAS

    # BELUM_LUNAS: tidak ada jatuh tempo
    if due_date is None:
        return STATUS_BELUM_LUNAS

    # LANCAR: belum jatuh tempo
    if evaluation_date < due_date:
        return STATUS_LANCAR

    delta = (evaluation_date - due_date).days

    # JATUH_TEMPO: dalam window 3 hari setelah due
    if 0 <= delta < JATUH_TEMPO_WINDOW_DAYS:
        return STATUS_JATUH_TEMPO

    # Lewat >= 3 hari: CASH_CPB atau PERINGATAN_3_HARI
    if paid <= AMOUNT_TOLERANCE and next_invoice_exists:
        return STATUS_CASH_CPB
    return STATUS_PERINGATAN_3_HARI


def compute_customer_status(statuses: Iterable[str]) -> str:
    """Agregat status customer = status terberat menurut PRIORITAS_STATUS."""
    items = {str(s or "").strip().upper() for s in statuses}
    for priority in PRIORITAS_STATUS:
        if priority in items:
            return priority
    return STATUS_LUNAS


def compute_agent_status(customer_statuses: Iterable[str]) -> str:
    """Agregat status agen = agregat status customer."""
    return compute_customer_status(customer_statuses)


# ---------------- Catatan & warning (naratif) ----------------
def invoice_catatan(
    status: str,
    *,
    outstanding: float = 0.0,
    total_pembayaran: float = 0.0,
    running_balance: float = 0.0,
) -> str:
    """Catatan naratif singkat untuk ditampilkan di laporan WhatsApp."""
    if status == STATUS_BUKAN_INVOICE:
        return "Belum ada invoice terbit (batch belum di-invoice)."
    if status == STATUS_LUNAS:
        if float(running_balance or 0) < -AMOUNT_TOLERANCE:
            return (
                f"Lunas (kelebihan bayar "
                f"Rp{abs(float(running_balance)):,.0f})".replace(",", ".")
            )
        return "Lunas."
    if status == STATUS_LEBIH_BAYAR:
        return (
            f"Pembayaran melebihi total invoice "
            f"(overpaid Rp{abs(float(outstanding or 0)):,.0f})".replace(",", ".")
        )
    if status == STATUS_BELUM_LUNAS:
        return "Belum ada jatuh tempo terdaftar."
    if status == STATUS_LANCAR:
        return "Belum jatuh tempo."
    if status == STATUS_JATUH_TEMPO:
        return "Dalam window 3 hari setelah jatuh tempo."
    if status == STATUS_PERINGATAN_3_HARI:
        return "Lewat jatuh tempo ≥ 3 hari."
    if status == STATUS_CASH_CPB:
        return (
            "Lewat jatuh tempo ≥ 3 hari, belum ada pembayaran, "
            "invoice berikutnya sudah terbit."
        )
    return "-"


def invoice_warning(status: str) -> bool:
    """True bila status memerlukan perhatian admin."""
    return status in {
        STATUS_JATUH_TEMPO,
        STATUS_PERINGATAN_3_HARI,
        STATUS_CASH_CPB,
    }


__all__ = [
    "STATUS_BUKAN_INVOICE",
    "STATUS_LUNAS", "STATUS_LEBIH_BAYAR",
    "STATUS_BELUM_LUNAS", "STATUS_LANCAR",
    "STATUS_JATUH_TEMPO", "STATUS_PERINGATAN_3_HARI", "STATUS_CASH_CPB",
    "PRIORITAS_STATUS",
    "AMOUNT_TOLERANCE", "JATUH_TEMPO_WINDOW_DAYS",
    "status_pelunasan",
    "compute_invoice_status", "compute_customer_status", "compute_agent_status",
    "invoice_catatan", "invoice_warning",
]