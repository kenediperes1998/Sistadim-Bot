# scripts/verify_tunneling_active.py
"""Cek apakah TunnelingService benar-benar berjalan."""
from __future__ import annotations
import sys
from pathlib import Path

_HERE = Path(__file__).resolve()
_ROOT = _HERE
while _ROOT.parent != _ROOT and not (_ROOT / "src").is_dir():
    _ROOT = _ROOT.parent
sys.path.insert(0, str(_ROOT))

from src.services.tunneling_service import TunnelingService

service = TunnelingService()
# start() idempotent — return True bila berhasil start, False bila config kurang
ok = service.start()
print(f"start() returned: {ok}")
print(f"status: {service.status()}")