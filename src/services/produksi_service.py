# /home/nitesane98/Documents/Sistadim-ERP/src/services/produksi_service.py
"""Production service + business rules produksi.

[FIX A7-1] `get_production_detail` sekarang mendelegasikan ke
`ProductionRepository.get_by_id()` agar kontrak record_id konsisten.
[FIX A7-2] `record_id` yang dikembalikan memakai `keterangan` dari DB
(bukan input user) agar konsisten.
"""
from __future__ import annotations

from typing import Any


def aggregate_m2(m2: Any, m2_10: Any) -> float | None:
    if m2 is None and m2_10 is None:
        return None
    return (m2 or 0.0) + (m2_10 or 0.0)


def compute_jumlah(m1: Any, m2: Any, m3: Any) -> float | None:
    vals = [v for v in (m1, m2, m3) if v is not None]
    if not vals:
        return None
    return float(sum(vals))


def pick_stok_akhir(stok_akhir_20: Any, stok_akhir_10: Any) -> Any:
    return stok_akhir_20 if stok_akhir_20 is not None else stok_akhir_10


def is_empty_produksi_row(
    stok_awal: Any, m1: Any, m2: Any, m2_10: Any, m3: Any,
    pengambilan: Any, stok_akhir_20: Any, stok_akhir_10: Any,
) -> bool:
    return all(v is None for v in [
        stok_awal, m1, m2, m2_10, m3, pengambilan,
        stok_akhir_20, stok_akhir_10,
    ])


class ProductionService:
    """Business rules produksi; POSTED tidak boleh sukses tanpa inventory movement."""

    STATUS_FLOW = {
        'DRAFT': {'SUBMITTED', 'CANCELLED'},
        'SUBMITTED': {'APPROVED', 'CANCELLED'},
        'APPROVED': {'POSTED', 'CANCELLED'},
        'POSTED': set(),
        'CANCELLED': set(),
    }

    def __init__(self, adapter=None, repository=None):
        if adapter is None:
            from src.adapters.spreadsheet_c.operasional import CProductionAdapter
            adapter = CProductionAdapter()
        self.adapter = adapter
        if repository is None:
            from src.repositories.produksi_repository import ProductionRepository
            repository = ProductionRepository(adapter=adapter)
        self.repository = repository

    def get_production(self, date, shift):
        return self.adapter.get_production(date, shift)

    def get_reconciliation(self, date, shift):
        return self.adapter.get_reconciliation(date, shift)

    def get_production_detail(self, record_id):
        # [FIX A7-1] Delegasi ke repository.get_by_id() agar parsing
        # record_id dan validasi konsisten satu tempat.
        return self.repository.get_by_id(record_id)

    @staticmethod
    def validate_create(data):
        from src.core.exceptions import BusinessRuleError
        if not isinstance(data, dict):
            raise BusinessRuleError('Data produksi harus object.')
        raw = data.get('jumlah')
        if raw is None:
            raw = data.get('total_produksi')
        try:
            qty = float(raw)
        except (TypeError, ValueError):
            raise BusinessRuleError('Jumlah produksi harus angka.')
        if qty <= 0:
            raise BusinessRuleError('Jumlah produksi harus > 0.')
        return {**data, 'status': 'DRAFT'}

    @classmethod
    def transition(cls, current, target):
        from src.core.exceptions import BusinessRuleError
        c = str(current or '').strip().upper()
        t = str(target or '').strip().upper()
        if t not in cls.STATUS_FLOW.get(c, set()):
            raise BusinessRuleError(f'Transisi produksi {c} → {t} tidak diizinkan.')
        return t

    @classmethod
    def approve_production(cls, current):
        return cls.transition(current, 'APPROVED')

    @classmethod
    def post_production(cls, current, *, inventory_movement_created: bool = False):
        from src.core.exceptions import BusinessRuleError
        if not inventory_movement_created:
            raise BusinessRuleError(
                'Produksi tidak boleh POSTED sebelum inventory_movement berhasil dibuat.'
            )
        return cls.transition(current, 'POSTED')


ProduksiService = ProductionService

__all__ = [
    "ProductionService",
    "ProduksiService",
    "aggregate_m2", "compute_jumlah",
    "pick_stok_akhir", "is_empty_produksi_row",
]