"""Seed `security.intent_synonym` dengan sinonim umum bahasa Indonesia.

Sumber: `_INTENT_SYNONYM_MAP` di `src.ai.nlu.pipeline` (dipindahkan ke DB)
        + augmentation untuk kasus umum ("faktur", "nota", "bill", dll.)

Idempotent: ON CONFLICT (phrase, canonical_intent) DO UPDATE.

Penggunaan:
    python -m scripts.db.seed_intent_synonym
    python -m scripts.db.seed_intent_synonym --dry-run
"""
from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

_THIS = Path(__file__).resolve()
_ROOT = _THIS.parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from sqlalchemy import text
from src.database.connection import pg_engine

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
log = logging.getLogger("seed_intent_synonym")


# ============================================================
# Data seed: (phrase, canonical_intent, priority)
# Priority ASC = didahulukan (frasa panjang sebaiknya < 100)
# ============================================================
SYNONYMS: list[tuple[str, str, int]] = [
    # --- invoice / faktur ---
    ("invoice",              "invoice_jatuh_tempo", 100),
    ("faktur",               "invoice_jatuh_tempo", 100),
    ("faktur agen",          "invoice_jatuh_tempo", 50),
    ("faktur per agen",      "invoice_jatuh_tempo", 50),
    ("nota",                 "invoice_jatuh_tempo", 100),
    ("nota tagihan",         "invoice_jatuh_tempo", 50),
    ("bill",                 "invoice_jatuh_tempo", 100),
    ("tagihan",              "invoice_jatuh_tempo", 100),
    ("kwitansi",             "invoice_jatuh_tempo", 100),
    ("invoice jatuh tempo",  "invoice_jatuh_tempo", 50),
    # --- penjualan ---
    ("penjualan",            "laporan_penjualan", 100),
    ("sales",                "laporan_penjualan", 100),
    ("transaksi",            "laporan_penjualan", 100),
    ("trx",                  "laporan_penjualan", 100),
    ("laporan penjualan",    "laporan_penjualan", 50),
    # --- pengiriman ---
    ("pengiriman",           "laporan_pengiriman", 100),
    ("delivery",             "laporan_pengiriman", 100),
    ("kirim",                "laporan_pengiriman", 100),
    ("laporan pengiriman",   "laporan_pengiriman", 50),
    # --- produksi ---
    ("produksi",             "laporan_produksi", 100),
    ("production",           "laporan_produksi", 100),
    ("pabrik",               "laporan_produksi", 100),
    ("laporan produksi",     "laporan_produksi", 50),
    # --- piutang / receivable ---
    ("piutang",              "laporan_piutang", 100),
    ("receivable",           "laporan_piutang", 100),
    ("outstanding",          "laporan_piutang", 100),
    ("penerimaan",           "laporan_piutang", 100),
    ("pendapatan",           "laporan_piutang", 100),
    # --- pembayaran ---
    ("pembayaran",           "laporan_pembayaran", 100),
    ("payment",              "laporan_pembayaran", 100),
    ("pelunasan",            "laporan_pembayaran", 100),
    # --- komisi ---
    ("komisi",               "laporan_komisi", 100),
    ("commission",           "laporan_komisi", 100),
    ("fee",                  "laporan_komisi", 100),
    # --- riject / reject ---
    ("riject",               "laporan_riject", 100),
    ("reject",               "laporan_riject", 100),
    ("retur",                "laporan_riject", 100),
    ("pengembalian",         "laporan_riject", 100),
    # --- cctv ---
    ("cctv",                 "laporan_cctv", 100),
    ("kamera",               "laporan_cctv", 100),
    # --- audit ---
    ("audit",                "laporan_audit", 100),
    ("audit log",            "laporan_audit", 50),
    # --- tagihan ---
    ("penagihan",            "laporan_penagihan",   50),
    ("tagihan",              "laporan_penagihan",   50),
    ("rekap penagihan",      "laporan_penagihan",   40),
    ("penagihan prioritas",  "penagihan_priority",  30),
    ("tagihan prioritas",    "penagihan_priority",  30),
    ("penagihan overdue",    "penagihan_overdue",   40),
    ("tagihan overdue",      "penagihan_overdue",   40),
]


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    p = argparse.ArgumentParser()
    p.add_argument("--dry-run", action="store_true")
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)

    log.info("Sumber: %d sinonim", len(SYNONYMS))
    if args.dry_run:
        for phrase, intent, prio in SYNONYMS[:10]:
            log.info("  %r → %s (prio=%d)", phrase, intent, prio)
        log.info("(dry-run: tidak menulis DB)")
        return 0

    written = 0
    try:
        with pg_engine.begin() as conn:
            for phrase, intent, prio in SYNONYMS:
                conn.execute(text("""
                    INSERT INTO security.intent_synonym
                        (phrase, canonical_intent, priority, is_active)
                    VALUES
                        (:phrase, :intent, :prio, TRUE)
                    ON CONFLICT (phrase, canonical_intent) DO UPDATE
                        SET priority  = EXCLUDED.priority,
                            is_active = TRUE,
                            updated_at = now()
                """), {
                    "phrase": phrase,
                    "intent": intent,
                    "prio":   prio,
                })
                written += 1
        log.info("Seed selesai: %d baris. Reload cache TTL 300s "
                 "(atau panggil SynonymRegistry().reload()).", written)
        return 0
    except Exception as exc:
        log.exception("Seed GAGAL: %s", exc)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())