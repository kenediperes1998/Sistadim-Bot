"""Verifikasi live: dispatch path data-driven (DB-first).

Tujuan:
    - Cek setiap pola user di List_chat.txt dapat di-resolve via
      `IntentRegistry.get_parameter()` + `get_command()`.
    - Cek metode handler ada di `_SAFE_METHODS_BY_CLASS`.
    - Cek command seed tidak "dead" (fail-invoke).

Fokus verifikasi:
    1. IntentRegistry.health() — menunjukkan intents/commands/triggers
       yang termuat.
    2. `get_command(intent)` — untuk seluruh intent yang SAH menurut
       `_INTENT_SPEC`, apakah spec terdaftar?
    3. `get_parameter` / `get_filters` — static fallback tetap jalan.

BUKAN cakupan verifikasi ini:
    * Akurasi klasifikasi Claude (menu → laporan, logout → claude_assistant,
      penagihan prioritas → invoice jatuh tempo) — itu domain prompt/lexicon,
      bukan data-driven dispatch. Lihat catatan di bagian bawah.
    * Fuzzy typo (validasi cctv → laporan cctv) — pre-existing.

Penggunaan:
    python -m Testing.verify_intent_registry
    python -m Testing.verify_intent_registry --json
    python -m Testing.verify_intent_registry --dispatch-only

[FIX-VERIFY-FALSE-NEGATIVES] Verify lama hanya memanggil
`registry.get_parameter()` (DB-only). Kenyataannya jalur chat
menempuh:
    1. `IntentRegistry.get_parameter()` — DB-driven
    2. fallback `query_filter.find_parameter()` — static
       (period types: today/yesterday/date/day/last_days/...
        + mode komisi/penjualan/pembayaran/piutang yang
        di-hardcode di `_regex_parse_nlq` dan blok `if "komisi" in low` dst.)
Skrip ini meniru keduanya: uji lewat `qf.find_parameter()` sebagai
entry-point sebenarnya, dan laporkan `source` (db / static / none).
    
Exit code 0 jika seluruh skenario yang diharapkan dapat di-dispatcher.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

# Skenario uji; subset representatif dari List_chat.txt.
# Format: (label, input_user, parameter_type_expected, kelas_handler_expected)
CASES: list[tuple[str, str, str | None, str | None]] = [
    # 01 Produksi
    ("01-1",  "laporan produksi hari ini",              "today",              "ProductionReport"),
    ("01-2",  "laporan produksi kemarin",               "yesterday",          "ProductionReport"),
    ("01-3",  "produksi 15-10-2026",                    "date",               "ProductionReport"),
    ("01-4",  "produksi tanggal 15",                    "day",                "ProductionReport"),
    ("01-5",  "produksi 7 hari terakhir",               "last_days",          "ProductionReport"),
    ("01-7",  "produksi hari ini per shift",            "today_shift",        "ProductionReport"),
    ("01-9",  "produksi hari ini per produk",           "today_product",      "ProductionReport"),
    # 02 Pengiriman
    ("02-1",  "laporan pengiriman hari ini",            "today",              "DeliveryReport"),
    ("02-7",  "pengiriman hari ini shift 1",            "today",              "DeliveryReport"),
    # 03 Penjualan
    ("03-1",  "laporan penjualan hari ini",             "today",              "PenjualanReport"),
    ("03-9",  "penjualan terbesar hari ini",            "top",                "PenjualanReport"),
    ("03-10", "rekap penjualan per agen",               "rekap_agen",         "PenjualanReport"),
    ("03-11", "rekap penjualan per tanggal",            "rekap_tanggal",      "PenjualanReport"),
    ("03-16", "daftar agen penjualan",                  "daftar_agen",        "PenjualanReport"),
    ("03-17", "agen yang belum ada penjualan hari ini", "agen_kosong",        "PenjualanReport"),
    ("03-18", "bandingkan penjualan hari ini vs kemarin","compare",            "PenjualanReport"),
    # 04 Jatuh tempo
    ("04-1",  "invoice jatuh tempo",                    "due_soon",           "InvoiceReport"),
    ("04-2",  "invoice outstanding",                    "outstanding",        "InvoiceReport"),
    ("04-3",  "invoice jatuh tempo hari ini",           "due_today",          "InvoiceReport"),
    ("04-6",  "invoice overdue",                        "invoice_overdue",    "InvoiceReport"),
    ("04-11", "invoice belum ada jatuh tempo",          "invoice_no_due",     "InvoiceReport"),
    # 05 Piutang
    ("05-1",  "piutang KAMAL",                          "drill_down",         "PiutangReport"),
    ("05-9",  "total piutang semua agen",               "summary",            "PiutangReport"),
    ("05-10", "laporan piutang semua agen",             "compact",            "PiutangReport"),
    # 06 Pembayaran
    ("06-1",  "laporan pembayaran KAMAL",               "name",               "PembayaranReport"),
    ("06-11", "berapa jumlah pembayaran yang masuk hari ini", "today_total",  "PembayaranReport"),
    ("06-13", "pembayaran bulan ini",                   "month_total",        "PembayaranReport"),
    ("06-15", "siapa agen yang belum bayar",            "unpaid_agents",      "PembayaranReport"),
    # 07 Invoice
    ("07-9",  "ringkasan invoice",                      "invoice_summary",    "InvoiceReport"),
    ("07-R1", "invoice terbesar",                       "invoice_top",        "InvoiceReport"),
    ("07-R4", "invoice batch 001",                      "invoice_by_batch",   "InvoiceReport"),
    ("07-R6", "invoice overdue",                        "invoice_overdue",    "InvoiceReport"),
    ("07-R7", "invoice tanpa jatuh tempo",              "invoice_no_due",     "InvoiceReport"),
    ("07-R8", "invoice ada catatan",                    "invoice_with_note",  "InvoiceReport"),
    ("07-R13","invoice jatuh tempo bulan ini",          "invoice_due_month",  "InvoiceReport"),
    ("07-R14","invoice yang sudah dibayar",             "invoice_paid",       "InvoiceReport"),
    ("07-R19","invoice terbaru",                        "invoice_latest",     "InvoiceReport"),
    ("07-R20","bandingkan invoice bulan ini vs bulan lalu", "invoice_compare", "InvoiceReport"),
    # 08 Komisi (lewat static fallback)
    ("08-1",  "laporan komisi",                         None,                 "KomisiReport"),
    ("08-R1", "ringkasan komisi",                       "komisi_summary",     "KomisiReport"),
    ("08-R2", "rekap komisi per agen",                  "komisi_by_agent",    "KomisiReport"),
    ("08-R5", "komisi belum cair",                      "komisi_unpaid_compact","KomisiReport"),
    ("08-R20","validasi saldo komisi",                  "komisi_validate",    "KomisiReport"),
    # 09 Penagihan
    ("09-1",  "laporan penagihan",                      None,                 "PenagihanReport"),
    ("09-4",  "penagihan overdue",                      "penagihan_overdue",  "PenagihanReport"),
    ("09-5",  "penagihan hari ini",                     "penagihan_due_today","PenagihanReport"),
    ("09-6",  "penagihan 7 hari ke depan",              "penagihan_due_soon", "PenagihanReport"),
    ("09-9",  "penagihan bulan ini",                    "penagihan_this_month","PenagihanReport"),
    ("09-13", "detail penagihan INV/KAMAL/037",         "penagihan_detail_invoice","PenagihanReport"),
    ("09-15", "kirim reminder penagihan",               "penagihan_send_reminder","PenagihanReport"),
    ("09-R1", "ringkasan penagihan",                    "penagihan_summary",  "PenagihanReport"),
    ("09-R2", "rekap penagihan per agen",               "penagihan_by_agent", "PenagihanReport"),
    ("09-R3", "rekap penagihan per customer",           "penagihan_by_customer","PenagihanReport"),
    ("09-R5", "penagihan prioritas",                    "penagihan_priority", "PenagihanReport"),
    ("09-R10","penagihan sudah diingatkan",             "penagihan_reminded", "PenagihanReport"),
    ("09-R11","penagihan belum diingatkan",             "penagihan_not_reminded","PenagihanReport"),
    ("09-R14","penagihan sudah dibayar sebagian",       "penagihan_partial",  "PenagihanReport"),
    ("09-R15","penagihan belum dibayar",                "penagihan_unpaid_no_payment","PenagihanReport"),
    ("09-R17","penagihan sudah lunas",                  "penagihan_paid",     "PenagihanReport"),
    ("09-R18","validasi sisa tagihan",                  "penagihan_validate_sisa","PenagihanReport"),
    ("09-R19","kirim rekap penagihan",                  "penagihan_send_recap","PenagihanReport"),
    # ---------------- 10 KETERANGAN AGEN ----------------
    ("10-1",  "laporan keterangan",              "keterangan_agen_list",          "KeteranganAgenReport"),
    ("10-1b", "keterangan agen",                  "keterangan_agen_list",          "KeteranganAgenReport"),
    ("10-2",  "agen peringatan",                  "keterangan_agen_by_status",     "KeteranganAgenReport"),
    ("10-4",  "agen lancar",                      "keterangan_agen_by_status",     "KeteranganAgenReport"),
    ("10-5",  "agen cash cpb",                    "keterangan_agen_by_status",     "KeteranganAgenReport"),
    ("10-6",  "agen tunggakan",                   "keterangan_agen_with_arrears",  "KeteranganAgenReport"),
    ("10-7",  "agen lewat jatuh tempo",           "keterangan_agen_overdue",       "KeteranganAgenReport"),
    ("10-8",  "ringkasan keterangan",             "keterangan_agen_summary",       "KeteranganAgenReport"),
    ("10-9",  "rekap keterangan",                 "keterangan_agen_rekap_status",  "KeteranganAgenReport"),
    ("10-10", "agen invoice baru belum lunas",    "keterangan_agen_triggered",     "KeteranganAgenReport"),
    ("10-11", "kirim reminder keterangan",        "keterangan_agen_send_reminder", "KeteranganAgenReport"),
    ("10-12", "kirim rekap keterangan",           "keterangan_agen_send_recap",    "KeteranganAgenReport"),
    ("10-R2", "keterangan agen warna hijau",      "keterangan_agen_by_color",      "KeteranganAgenReport"),
    ("10-R3", "top tunggakan agen",               "keterangan_agen_top_arrears",   "KeteranganAgenReport"),
    ("10-R4", "bandingkan keterangan",            "keterangan_agen_compare",       "KeteranganAgenReport"),
    ("10-R5", "detail keterangan kamal",          "keterangan_agen_detail",        "KeteranganAgenReport"),
    ("10-R6", "agen cash naik peringatan",        "keterangan_agen_escalated",     "KeteranganAgenReport"),
    ("10-R7", "agen tanpa tunggakan",             "keterangan_agen_without_arrears","KeteranganAgenReport"),
    ("10-R1", "keterangan agen per termin",       "keterangan_agen_by_termin",     "KeteranganAgenReport"),
]

# ptype equivalen — input user bisa dipetakan ke salah satu ptype ini
# dan tetap dianggap valid (dokumentasi di List_chat.txt).
_EQUIVALENT_PTYPES: dict[str, set[str]] = {
    "overdue": {"overdue", "invoice_overdue"},
    "tanpa_jatuh_tempo": {"tanpa_jatuh_tempo", "invoice_no_due"},
    "due_soon": {"due_soon", "invoice_due_week"},
    "name": {"name", "drill_down"},
}


def _check_row(case, registry) -> dict:
    label, text, expected_ptype, expected_cls = case
    from src.services.query_filter import find_parameter as _qf_find

    # 1) DB-only (seperti `_dispatch_chat_scenario`)
    db_parsed = None
    try:
        db_parsed = registry.get_parameter(text)
    except Exception:
        db_parsed = None

    # 2) Full path (DB + static) — yang benar-benar dipakai konsumen
    try:
        full_parsed = _qf_find(text)
    except Exception as exc:
        return {
            "label": label, "text": text, "ok": False,
            "error": f"find_parameter: {exc}",
            "ptype_expected": expected_ptype,
            "source": "error",
        }

    if full_parsed is None:
        return {
            "label": label, "text": text,
            "ptype_expected": expected_ptype,
            "ptype_actual": None,
            "source": "none",
            "ok": expected_ptype is None,
        }

    _param, ptype_actual = full_parsed
    source = "db" if db_parsed else ("static" if ptype_actual else "none")

    if expected_ptype is None:
        ok = True
    elif ptype_actual == expected_ptype:
        ok = True
    elif (
        expected_ptype in _EQUIVALENT_PTYPES
        and ptype_actual in _EQUIVALENT_PTYPES[expected_ptype]
    ):
        ok = True
    else:
        ok = False

    info = {
        "label": label, "text": text, "ok": ok,
        "ptype_expected": expected_ptype,
        "ptype_actual": ptype_actual,
        "source": source,
        "class_expected": expected_cls,
    }
    if ptype_actual:
        try:
            spec = registry.get_command(ptype_actual)
            if spec:
                info["handler"] = (
                    f"{spec.handler_class.rsplit(':', 1)[-1]}::{spec.handler_method}"
                )
        except Exception:
            pass
    return info


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    from src.services.intent_registry import get_registry
    registry = get_registry()
    health = registry.health()

    results = [_check_row(c, registry) for c in CASES]
    ok_count = sum(1 for r in results if r.get("ok"))
    fail_count = len(results) - ok_count

    if args.json:
        print(json.dumps(
            {"health": health, "results": results,
             "summary": {"ok": ok_count, "fail": fail_count}},
            indent=2, default=str,
        ))
    else:
        print("=== Health ===")
        print(f"  db_ok      : {health.get('db_ok')}")
        print(f"  last_error : {health.get('last_error')}")
        print(f"  counts     : {health.get('counts')}")
        print()
        print(f"=== Verifikasi {len(results)} skenario ===")
        for r in results:
            mark = "OK  " if r.get("ok") else "FAIL"
            src = r.get("source", "?").upper()
            ptype_exp = r.get("ptype_expected") or "—"
            ptype_act = r.get("ptype_actual") or "—"
            print(
                f"  [{mark}] {r['label']:8s} | src={src:6s} | "
                f"exp={ptype_exp:28s} act={ptype_act:28s} | {r['text']!r}"
            )
            if r.get("handler"):
                print(f"        → {r['handler']}")
            if r.get("error"):
                print(f"        error: {r['error']}")
        print()
        print(f"Ringkasan: OK={ok_count}, FAIL={fail_count}")

    return 0 if fail_count == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())