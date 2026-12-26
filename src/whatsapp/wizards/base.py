# /home/nitesane98/Documents/Sistadim-ERP/src/whatsapp/wizards/base.py
"""Registry wizard step-by-step.

Kontrak (data-driven, bukan asumsi):
  - Setiap wizard mendaftar via `register_wizard(WizardSpec(...))` sekali
    saat modul diimpor.
  - `start(handler, sender, user_id)` dipanggil saat context untuk action
    belum ada (atau berbeda).
  - `step(handler, sender, text, context)` dipanggil saat context sudah
    aktif dan action cocok dengan nama wizard.
  - `handler` adalah `WhatsAppCommandHandler` — wizard mengakses
    `handler.context_manager`, `handler._authorize(...)`,
    `handler._get_user_id(...)`, `handler.crud`, `handler.user_service`,
    dst. lewat parameter ini (bukan lewat import langsung).

Keuntungan:
  - `command_handler.py` tidak lagi memuat logika step-by-step.
  - `_STEP_ACTIONS` di command_handler di-derive dari registry →
    tidak ada risiko drift (hardcoded dobel).
  - Wizard dapat diuji isolasi dengan handler tiruan.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable


@dataclass(frozen=True)
class WizardSpec:
    name: str
    total_steps: int
    start: Callable[[Any, str, str], dict]
    step: Callable[[Any, str, str, dict], dict]
    description: str = ""


WIZARD_REGISTRY: dict[str, WizardSpec] = {}


def register_wizard(spec: WizardSpec) -> None:
    key = str(spec.name or "").strip()
    if not key:
        raise ValueError("Wizard name wajib diisi.")
    if key in WIZARD_REGISTRY:
        raise ValueError(f"Wizard '{key}' sudah terdaftar.")
    WIZARD_REGISTRY[key] = spec


def get_wizard(name: str) -> WizardSpec | None:
    return WIZARD_REGISTRY.get(str(name or "").strip())


def all_wizard_names() -> frozenset[str]:
    return frozenset(WIZARD_REGISTRY.keys())


__all__ = [
    "WizardSpec",
    "WIZARD_REGISTRY",
    "register_wizard",
    "get_wizard",
    "all_wizard_names",
]