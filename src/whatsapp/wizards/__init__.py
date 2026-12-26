"""Paket wizard step-by-step ChatBot-MPA.

Import modul wizard di bawah WAJIB agar `register_wizard()` dijalankan
saat `src.whatsapp.wizards` diimpor oleh `command_handler`.

Modul yang belum tersedia di-skip dengan aman (transisi bertahap) —
`ImportError` ditelan, tetapi `WIZARD_REGISTRY` tetap konsisten dengan
modul yang berhasil diimpor.
"""
from __future__ import annotations

from src.whatsapp.wizards.base import (
    WIZARD_REGISTRY,
    WizardSpec,
    all_wizard_names,
    get_wizard,
    register_wizard,
)

_WIZARD_MODULES: tuple[str, ...] = (
    "produksi",
    "penjualan",
    "pengiriman",
    "pembayaran",
    "cctv_validasi",
    "invoice_gate",
    "komisi_pencairan",
)

for _mod in _WIZARD_MODULES:
    try:
        __import__(f"src.whatsapp.wizards.{_mod}")
    except ImportError:
        pass


__all__ = [
    "WizardSpec",
    "WIZARD_REGISTRY",
    "register_wizard",
    "get_wizard",
    "all_wizard_names",
]