# /home/nitesane98/Documents/Sistadim-ERP/src/whatsapp/flows/__init__.py
"""Sub-paket flows — generic CRUD state untuk menu Kelola/Hapus.

Bukan menggantikan `src/whatsapp/crud.py` (modul WhatsAppCrud).
Folder ini hanya menyimpan fungsi state-machine yang dipanggil dari
`WhatsAppCommandHandler`.
"""
from __future__ import annotations

from src.whatsapp.flows.generic import (
    start_generic_crud_flow,
    handle_generic_crud_context,
)

__all__ = ["start_generic_crud_flow", "handle_generic_crud_context"]