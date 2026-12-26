# /home/nitesane98/Documents/Sistadim-ERP/src/sync/conflict.py
"""Last Write Wins decision."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class ConflictDecision:
    winner: str           # 'PG' | 'SHEETS'
    reason: str
    pg_ts: datetime | None
    sheets_ts: datetime | None


class LastWriteWins:
    """Pilih pemenang berdasarkan timestamp + tie-break hash.

    Parameter:
        pg_authoritative: bila true, PG menang saat timestamp sama.
    """

    def __init__(self, pg_authoritative: bool = True):
        self.pg_authoritative = bool(pg_authoritative)

    def decide(
        self,
        *,
        pg_ts: datetime | None,
        sheets_ts: datetime | None,
        pg_hash: str | None,
        sheets_hash: str | None,
    ) -> ConflictDecision:
        if pg_hash == sheets_hash:
            return ConflictDecision("PG", "same-hash", pg_ts, sheets_ts)
        if pg_ts is None:
            return ConflictDecision("SHEETS", "pg-ts-missing", pg_ts, sheets_ts)
        if sheets_ts is None:
            return ConflictDecision("PG", "sheets-ts-missing", pg_ts, sheets_ts)
        if pg_ts > sheets_ts:
            return ConflictDecision("PG", "pg-newer", pg_ts, sheets_ts)
        if sheets_ts > pg_ts:
            return ConflictDecision("SHEETS", "sheets-newer", pg_ts, sheets_ts)
        # Tie-break
        if self.pg_authoritative:
            return ConflictDecision("PG", "tie-pg-auth", pg_ts, sheets_ts)
        return ConflictDecision("SHEETS", "tie-sheets-auth", pg_ts, sheets_ts)


__all__ = ["LastWriteWins", "ConflictDecision"]