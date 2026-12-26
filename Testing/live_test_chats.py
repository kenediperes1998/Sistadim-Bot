"""Live test: mensimulasikan chat user melalui pipeline lengkap.

Klasifikasi hasil (3 kategori):
    - `db_dispatch`       : ptype + spec DB ditemukan → `.invoke()` (atau dry-run).
    - `static_fallback`   : ptype dikenali, tapi production menangani via
                            `_report_map` di `_execute_nlu_result` (bukan DB).
                            Contoh: `today`, `rekap_agen`, `komisi_summary`,
                            `daftar_agen`, `summary` (Penjualan).
    - `no_match`          : ptype tidak dikenali → FAIL.

Penggunaan:
    python -m Testing.live_test_chats --dry-run
    python -m Testing.live_test_chats --timeout 5.0
    python -m Testing.live_test_chats --filter keterangan
    python -m Testing.live_test_chats --json
"""
from __future__ import annotations

import argparse
import json
import signal
import sys
import traceback
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))


class InvokeTimeout(Exception):
    pass


# Ptype standar yang di-skip `_dispatch_chat_scenario` — di-handle oleh
# jalur lama (`_report_map` di `_execute_nlu_result`) dengan default period.
_STANDARD_PERIODS = frozenset({
    "today", "yesterday", "date", "month", "year", "last_days",
    "range", "latest", "name", "due_today", "due_date",
    "due_day", "due_soon", "day",
})

# Ptype non-standar yang TIDAK punya baris di `intent_command` (belum di
# `_EXTRA_COMMANDS`) tapi production menanganinya via `_report_map` +
# `report.generate(param, ptype, filters=...)`. Data-driven dari
# `command_handler.py::_execute_nlu_result` + `src/reports/*`.
_STATIC_REPORT_PTYPES = frozenset({
    # PenjualanReport
    "summary", "top", "rekap_agen", "rekap_tanggal", "rekap_produk",
    "daftar_agen", "agen_kosong", "compare", "batch",
    # PiutangReport
    "compact", "drill_down",
    # PembayaranReport
    "today_total", "month_total", "unpaid_agents", "per_agent",
    "rekap_tanggal", "invoice", "detail",
    # KomisiReport
    "komisi_summary", "komisi_totals", "komisi_by_agent",
    "komisi_this_month", "komisi_unpaid_compact", "komisi_paid_compact",
    "komisi_top_saldo", "komisi_top_komisi", "komisi_by_customer",
    "komisi_by_agent_customer", "komisi_by_date", "komisi_compare",
    "komisi_export", "komisi_send_recap", "komisi_by_rate",
    "komisi_detail_agent", "komisi_paid_invoices",
    "komisi_unpaid_no_payment", "komisi_validate",
    # ProduksiReport
    "today_shift", "yesterday_shift", "today_product", "yesterday_product",
    # InvoiceReport (fallback saat DB tidak lengkap)
    "bulan_ini",
})

# Bare report — `find_parameter` return (None, None) tapi production
# menanganinya via `_report_map[normalized].generate(None, None, ...)`.
_BARE_REPORTS = frozenset({
    "laporan penjualan", "laporan pengiriman", "laporan produksi",
    "laporan piutang", "laporan komisi", "laporan pembayaran",
    "laporan riject", "laporan cctv", "laporan keterangan",
    "laporan penagihan", "invoice jatuh tempo",
    "list belum pembayaran",
})


PHRASES: list[tuple[str, str]] = [
    ("01-1",  "laporan produksi hari ini"),
    ("01-2",  "laporan produksi kemarin"),
    ("01-3",  "produksi 15-10-2026"),
    ("01-5",  "produksi 7 hari terakhir"),
    ("01-7",  "produksi hari ini per shift"),
    ("01-9",  "produksi hari ini per produk"),
    ("02-1",  "laporan pengiriman hari ini"),
    ("02-2",  "pengiriman kemarin"),
    ("02-5",  "pengiriman 7 hari terakhir"),
    ("02-7",  "pengiriman hari ini shift 1"),
    ("03-1",  "laporan penjualan hari ini"),
    ("03-2",  "penjualan KAMAL"),
    ("03-7",  "total penjualan hari ini"),
    ("03-9",  "penjualan terbesar hari ini"),
    ("03-10", "rekap penjualan per agen"),
    ("03-11", "rekap penjualan per tanggal"),
    ("03-12", "rekap penjualan per produk"),
    ("03-16", "daftar agen penjualan"),
    ("03-17", "agen yang belum ada penjualan hari ini"),
    ("03-18", "bandingkan penjualan hari ini vs kemarin"),
    ("04-1",  "invoice jatuh tempo"),
    ("04-2",  "invoice outstanding"),
    ("04-3",  "invoice jatuh tempo hari ini"),
    ("04-6",  "invoice overdue"),
    ("04-11", "invoice belum ada jatuh tempo"),
    ("05-1",  "piutang KAMAL"),
    ("05-9",  "total piutang semua agen"),
    ("05-10", "laporan piutang semua agen"),
    ("06-1",  "laporan pembayaran KAMAL"),
    ("06-5",  "laporan pembayaran hari ini"),
    ("06-9",  "ringkasan pembayaran"),
    ("06-10", "daftar pembayaran"),
    ("06-11", "berapa jumlah pembayaran yang masuk hari ini"),
    ("06-13", "pembayaran bulan ini"),
    ("06-14", "pembayaran terbesar"),
    ("06-15", "siapa agen yang belum bayar"),
    ("06-16", "total pembayaran per agen"),
    ("06-19", "rekap pembayaran per tanggal"),
    ("07-9",  "ringkasan invoice"),
    ("07-R1", "invoice terbesar"),
    ("07-R4", "invoice batch 001"),
    ("07-R6", "invoice overdue"),
    ("07-R7", "invoice tanpa jatuh tempo"),
    ("07-R8", "invoice ada catatan"),
    ("07-R13","invoice jatuh tempo bulan ini"),
    ("07-R14","invoice yang sudah dibayar"),
    ("07-R19","invoice terbaru"),
    ("07-R20","bandingkan invoice bulan ini vs bulan lalu"),
    ("08-1",  "laporan komisi"),
    ("08-2",  "laporan komisi KAMAL"),
    ("08-R1", "ringkasan komisi"),
    ("08-R2", "rekap komisi per agen"),
    ("08-R3", "total saldo komisi"),
    ("08-R4", "komisi bulan ini"),
    ("08-R5", "komisi belum cair"),
    ("08-R7", "top saldo komisi"),
    ("08-R20","validasi saldo komisi"),
    ("09-1",  "laporan penagihan"),
    ("09-2",  "laporan penagihan KAMAL"),
    ("09-4",  "penagihan overdue"),
    ("09-5",  "penagihan hari ini"),
    ("09-6",  "penagihan 7 hari ke depan"),
    ("09-13", "detail penagihan INV/KAMAL/037"),
    ("09-15", "kirim reminder penagihan"),
    ("09-R1", "ringkasan penagihan"),
    ("09-R2", "rekap penagihan per agen"),
    ("09-R3", "rekap penagihan per customer"),
    ("09-R5", "penagihan prioritas"),
    ("09-R10","penagihan sudah diingatkan"),
    ("09-R11","penagihan belum diingatkan"),
    ("09-R14","penagihan sudah dibayar sebagian"),
    ("09-R15","penagihan belum dibayar"),
    ("09-R17","penagihan sudah lunas"),
    ("09-R18","validasi sisa tagihan"),
    ("09-R19","kirim rekap penagihan"),
    ("10-1",  "laporan keterangan"),
    ("10-1b", "keterangan agen"),
    ("10-2",  "agen peringatan"),
    ("10-3",  "keterangan agen KAMAL"),
    ("10-4",  "agen lancar"),
    ("10-5",  "agen cash cpb"),
    ("10-6",  "agen tunggakan"),
    ("10-7",  "agen lewat jatuh tempo"),
    ("10-8",  "ringkasan keterangan"),
    ("10-9",  "rekap keterangan"),
    ("10-10", "agen invoice baru belum lunas"),
    ("10-11", "kirim reminder keterangan"),
    ("10-R1", "keterangan agen per termin"),
    ("10-R2", "keterangan agen warna hijau"),
    ("10-R3", "top tunggakan agen"),
    ("10-R4", "bandingkan keterangan bulan ini vs bulan lalu"),
    ("10-R5", "detail keterangan KAMAL"),
    ("10-R6", "agen cash naik peringatan"),
    ("10-R7", "agen tanpa tunggakan"),
    ("10-R8", "kirim rekap keterangan"),
]


def _truncate(text: str, n: int = 160) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= n else text[:n].rstrip() + "…"


def _strip_generic_q(filters: dict, raw: str) -> dict:
    if not isinstance(filters, dict):
        return {}
    q = str(filters.get("q") or "").strip()
    if not q:
        return filters
    if " ".join(q.lower().split()) == " ".join(str(raw or "").lower().split()):
        return {k: v for k, v in filters.items() if k != "q"}
    return filters


def _invoke_with_timeout(spec, text, param, ptype, filters, timeout):
    if not hasattr(signal, "SIGALRM") or not hasattr(signal, "setitimer"):
        return spec.invoke(
            raw_text=text, parameter=param,
            parameter_type=ptype, filters=filters,
        )

    def _handler(signum, frame):
        raise InvokeTimeout()

    old = signal.signal(signal.SIGALRM, _handler)
    try:
        signal.setitimer(signal.ITIMER_REAL, max(float(timeout), 1.0))
        return spec.invoke(
            raw_text=text, parameter=param,
            parameter_type=ptype, filters=filters,
        )
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0.0)
        signal.signal(signal.SIGALRM, old)


def _run_one(
    label: str, text: str, registry, *,
    dry_run: bool = False, timeout: float = 10.0,
) -> dict:
    result: dict = {"label": label, "text": text}
    normalized = " ".join(str(text or "").strip().lower().split())

    # 1. DB-first (mirror _dispatch_chat_scenario)
    db_parsed = None
    source = "none"
    try:
        db_parsed = registry.get_parameter(text)
        if db_parsed is not None:
            source = "db"
    except Exception:
        db_parsed = None

    parsed = db_parsed

    # 2. Static fallback (mirror RuleIntentParser via _execute_nlu_result)
    if parsed is None:
        try:
            from src.services.query_filter import find_parameter as _qf_find
            sp = _qf_find(text)
            if sp is not None and (sp[1] or sp[0]):
                parsed = sp
                source = "static"
        except Exception:
            parsed = None

    # 3. Bare report — find_parameter return (None, None) tapi production
    #    tetap menangani via _report_map[normalized].generate(None, None).
    if parsed is None or (parsed[1] is None and parsed[0] is None):
        if normalized in _BARE_REPORTS:
            result["mode"] = "static_nlu_default"
            result["source"] = "nlu"
            result["ok"] = True
            result["note"] = (
                f"bare report '{normalized}' — production uses "
                f"_report_map.generate(None, None)"
            )
            return result
        result["mode"] = "no_match"
        result["source"] = source
        result["ok"] = False
        return result

    param, ptype = parsed
    result["parameter"] = param
    result["ptype"] = ptype
    result["source"] = source

    if not ptype:
        if normalized in _BARE_REPORTS:
            result["mode"] = "static_nlu_default"
            result["ok"] = True
            return result
        result["mode"] = "no_ptype"
        result["ok"] = False
        return result

    # 4. Lookup DB command spec
    try:
        spec = registry.get_command(ptype)
    except Exception:
        spec = None

    if spec is not None:
        result["handler"] = f"{spec.handler_class}::{spec.handler_method}"
    else:
        # 5. Classification for ptypes tanpa DB intent_command
        if ptype in _STANDARD_PERIODS:
            result["mode"] = "static_period_fallback"
            result["ok"] = True
            result["note"] = "period type — production uses _report_map"
            return result
        if ptype in _STATIC_REPORT_PTYPES:
            result["mode"] = "static_report_fallback"
            result["ok"] = True
            result["note"] = (
                "no DB intent_command; production uses "
                "_report_map + report.generate(param, ptype)"
            )
            return result
        result["mode"] = "no_command"
        result["ok"] = False
        result["note"] = "ptype not in DB and not in static fallback set"
        return result

    # 6. Dry-run: cukup resolusi ptype + spec
    if dry_run:
        result["mode"] = "dry_run_ok"
        result["ok"] = True
        return result

    # 7. Filters (mirror _dispatch_chat_scenario)
    try:
        from src.services.query_filter import find_filters as _qf_filters
        filters = _qf_filters(text) or {}
    except Exception:
        filters = {}
    filters = _strip_generic_q(filters, text)

    # 8. Invoke dengan timeout
    try:
        out = _invoke_with_timeout(
            spec, text, param, ptype, filters, timeout,
        )
    except InvokeTimeout:
        result["mode"] = "invoke_timeout"
        result["error"] = f"timeout > {timeout}s"
        result["ok"] = False
        return result
    except Exception:
        result["mode"] = "invoke_exception"
        result["error"] = traceback.format_exc(limit=2)
        result["ok"] = False
        return result

    if out is None:
        result["mode"] = "invoke_returned_none"
        result["ok"] = False
        return result

    if isinstance(out, dict):
        msg = out.get("message") or out.get("error") or ""
        status_upper = str(out.get("status") or "").upper()
        result["message_preview"] = _truncate(msg)
        result["status"] = out.get("status")
        result["ok"] = bool(msg) and status_upper not in {"ERROR", "FAILED"}
    else:
        result["ok"] = True

    result["mode"] = "ok"
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Live test dispatch ChatBot-MPA.",
    )
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--filter", default=None)
    parser.add_argument(
        "--dry-run", action="store_true",
        help="Skip .invoke() — verifikasi dispatch + klasifikasi saja.",
    )
    parser.add_argument(
        "--timeout", type=float, default=10.0,
        help="Timeout per .invoke() dalam detik (default: 10).",
    )
    args = parser.parse_args(argv)

    from src.services.intent_registry import get_registry
    registry = get_registry()

    phrases = PHRASES
    if args.filter:
        needle = args.filter.lower()
        phrases = [
            p for p in phrases
            if needle in p[0].lower() or needle in p[1].lower()
        ]

    try:
        results = [
            _run_one(
                label, text, registry,
                dry_run=args.dry_run, timeout=args.timeout,
            )
            for label, text in phrases
        ]
    except KeyboardInterrupt:
        print(
            "\n[INTERRUPTED] Verifikasi dibatalkan. "
            "Gunakan --dry-run untuk skip query DB, atau --timeout "
            "untuk batasi durasi per item.",
            file=sys.stderr,
        )
        return 130

    # Klasifikasi 3 kategori
    db_ok = sum(1 for r in results if r.get("mode") in {
        "dry_run_ok", "ok",
    })
    static_ok = sum(1 for r in results if r.get("mode") in {
        "static_period_fallback", "static_report_fallback",
        "static_nlu_default",
    })
    fails = sum(1 for r in results if not r.get("ok"))

    if args.json:
        print(json.dumps(
            {
                "results": results,
                "summary": {
                    "db_ok": db_ok,
                    "static_fallback": static_ok,
                    "fail": fails,
                    "total": len(results),
                },
                "mode": "dry_run" if args.dry_run else "invoke",
            },
            indent=2, default=str,
        ))
    else:
        for r in results:
            mark = "OK  " if r.get("ok") else "FAIL"
            mode = r.get("mode", "?")
            print(
                f"[{mark}] {r['label']:8s} | mode={mode:24s} | "
                f"{r['text']!r}"
            )
            if r.get("handler"):
                print(f"        handler : {r['handler']}")
            if r.get("ptype"):
                print(f"        ptype   : {r['ptype']}"
                      f" (src={r.get('source', '?')})")
            if r.get("note"):
                print(f"        note    : {r['note']}")
            if r.get("message_preview"):
                print(f"        message : {r['message_preview']}")
            if r.get("error"):
                print(f"        error   : {r['error'].splitlines()[-1]}")
        print()
        print(f"Mode      : {'dry-run' if args.dry_run else 'invoke'}")
        print(
            f"Ringkasan : DB={db_ok}, STATIC={static_ok}, "
            f"FAIL={fails}, TOTAL={len(results)}"
        )

    return 0 if fails == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())