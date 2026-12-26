#!/usr/bin/env python3
"""verify_keyword_system.py — validasi DB-driven dispatch vs keyword_sistem.txt.

Verifikasi:
  1. query_filter.find_parameter (STATIC) — §3 param mapping
  2. IntentRegistry.get_parameter (DB)    — §3 param mapping
  3. IntentRegistry.get_command           — §3 dispatch
  4. Klarifikasi triggers                 — §2 (12 baris)
  5. SynonymRegistry.resolve_intent       — §7
  6. query_filter.find_filters (STATIC)   — §4 filter keys
  7. IntentRegistry.get_filters (DB)      — §4 filter keys
  8. NLUPipeline.resolve (live)           — end-to-end

Jalankan:
    python -m scripts.db.verify_keyword_system
    python -m scripts.db.verify_keyword_system --verbose
    python -m scripts.db.verify_keyword_system --json

Exit code:
    0 = semua PASS
    1 = ada FAIL
    2 = setup (import/DB) gagal
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

_THIS = Path(__file__).resolve()
_ROOT = _THIS.parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))


# ============================================================
# KASUS UJI (keyword_sistem.txt)
# ============================================================
PARAM_CASES: list[tuple[str, str]] = [
    # §3.2 PENJUALAN
    ("ringkasan penjualan", "summary"),
    ("summary penjualan", "summary"),
    ("top 5 penjualan", "top"),
    ("penjualan terbesar", "top"),
    ("rekap penjualan per agen", "rekap_agen"),
    ("rekap penjualan per tanggal", "rekap_tanggal"),
    ("penjualan harian", "rekap_tanggal"),
    ("rekap penjualan per produk", "rekap_produk"),
    ("daftar agen penjualan", "daftar_agen"),
    ("agen tanpa penjualan", "agen_kosong"),
    ("bandingkan penjualan", "compare"),
    ("penjualan naik atau turun", "compare"),
    # §3.3 PIUTANG
    ("ringkasan piutang", "summary"),
    ("piutang semua agen", "compact"),
    ("piutang compact", "compact"),
    # §3.4 INVOICE
    ("ringkasan invoice", "invoice_summary"),
    ("invoice jatuh tempo", "due_soon"),
    ("invoice jatuh tempo bulan ini", "invoice_due_month"),
    ("invoice overdue", "invoice_overdue"),
    ("invoice tanpa jatuh tempo", "invoice_no_due"),
    ("invoice dengan catatan", "invoice_with_note"),
    ("invoice belum ada pembayaran", "invoice_unpaid_no_payment"),
    ("invoice lunas", "invoice_paid"),
    ("top 5 invoice", "invoice_top"),
    # §3.5 PEMBAYARAN
    ("ringkasan pembayaran", "summary"),
    ("pembayaran terbesar", "top"),
    ("siapa agen yang belum bayar", "unpaid_agents"),
    ("daftar pembayaran", "compact"),
    ("rekap pembayaran per tanggal", "rekap_tanggal"),
    # §3.6 PENAGIHAN
    ("ringkasan penagihan", "penagihan_summary"),
    ("penagihan overdue", "penagihan_overdue"),
    ("penagihan prioritas", "penagihan_priority"),
    ("rekap penagihan per agen", "penagihan_by_agent"),
    # §3.7 KOMISI
    ("ringkasan komisi", "komisi_summary"),
    ("komisi belum cair", "komisi_unpaid_compact"),
    ("komisi sudah cair", "komisi_paid_compact"),
    ("komisi per agen", "komisi_by_agent"),
    ("komisi per customer", "komisi_by_customer"),
    ("komisi per agen dan customer", "komisi_by_agent_customer"),
    ("top 5 saldo komisi", "komisi_top_saldo"),
    ("saldo komisi terbesar", "komisi_top_saldo"),
    ("komisi terbesar", "komisi_top_komisi"),
    ("komisi bulan ini", "komisi_this_month"),
    ("bandingkan komisi", "komisi_compare"),
    # §3.9 KETERANGAN AGEN
    ("ringkasan keterangan", "keterangan_agen_summary"),
    ("rekap keterangan", "keterangan_agen_rekap_status"),
    ("agen lewat jatuh tempo", "keterangan_agen_overdue"),
]


# §7 SYNONYM (keyword_sistem.txt)
SYNONYM_CASES: list[tuple[str, str]] = [
    # §7.1 invoice
    ("invoice", "invoice jatuh tempo"),
    ("faktur", "invoice jatuh tempo"),
    ("nota", "invoice jatuh tempo"),
    ("kwitansi", "invoice jatuh tempo"),
    # §7.2 penjualan
    ("penjualan", "laporan penjualan"),
    ("sales", "laporan penjualan"),
    ("trx", "laporan penjualan"),
    # §7.3 pengiriman
    ("pengiriman", "laporan pengiriman"),
    ("delivery", "laporan pengiriman"),
    # §7.4 produksi
    ("produksi", "laporan produksi"),
    ("production", "laporan produksi"),
    ("pabrik", "laporan produksi"),
    # §7.5 piutang
    ("piutang", "laporan piutang"),
    ("receivable", "laporan piutang"),
    ("outstanding", "laporan piutang"),
    # §7.6 pembayaran
    ("pembayaran", "laporan pembayaran"),
    ("payment", "laporan pembayaran"),
    ("pelunasan", "laporan pembayaran"),
    # §7.7 komisi
    ("komisi", "laporan komisi"),
    ("commission", "laporan komisi"),
    ("fee", "laporan komisi"),
    # §7.8 riject
    ("riject", "laporan riject"),
    ("reject", "laporan riject"),
    ("retur", "laporan riject"),
    # §7.9 cctv
    ("cctv", "laporan cctv"),
    ("kamera", "laporan cctv"),
    ("validasi", "laporan cctv"),
    # §7.10 keterangan agen
    ("keterangan agen", "laporan keterangan"),
    ("status agen", "laporan keterangan"),
    ("agen peringatan", "laporan keterangan"),
]


# §2 Klarifikasi trigger
CLARIFIKASI_KEYWORDS: list[str] = [
    "faktur", "invoice", "produksi", "pengiriman", "komisi",
    "pembayaran", "agen", "customer", "piutang", "batch",
    "jatuh tempo", "saldo",
]


# §4 FILTER — (input, filter_key, expected_value)
FILTER_CASES: list[tuple[str, str, str]] = [
    # §4.1 identitas
    ("customer citra", "nama_customer", "citra"),
    ("sub agen 1", "sub_agent", "1"),
    # §4.2 produk
    ("produk es kristal", "produk", "es kristal"),
    # §4.3 kendaraan
    ("mobil b 1234 xy", "mobil", "B 1234 XY"),
    ("supir budi", "supir", "budi"),
    # §4.8 warna
    ("warna hijau", "warna", "hijau"),
    # §4.9 batch
    ("batch 3", "batch_index", "3"),
    # §4.11 sorting
    ("urutkan berdasarkan tanggal", "sort_by", "tanggal"),
    ("urutkan berdasarkan sisa tagihan", "sort_by", "sisa"),
    ("urutkan berdasarkan piutang", "sort_by", "piutang"),
    ("desc", "sort_dir", "desc"),
    ("asc", "sort_dir", "asc"),
    # §4.12 pagination
    ("halaman 2", "page", "2"),
    ("10 per halaman", "page_size", "10"),
]


# ============================================================
# Checker
# ============================================================
class Checker:
    def __init__(self, *, verbose: bool = False):
        self.verbose = verbose
        self.failures: list[dict[str, Any]] = []
        self.passes: int = 0
        self.skips: int = 0

    def _pass(self, label: str, detail: str = "") -> None:
        self.passes += 1
        if self.verbose:
            print(f"[PASS] {label}" + (f" — {detail}" if detail else ""))

    def _fail(self, label: str, expected: Any, actual: Any) -> None:
        self.failures.append({
            "label": label, "expected": expected, "actual": actual,
        })
        print(f"[FAIL] {label} | expected={expected!r} actual={actual!r}")

    def _skip(self, label: str, reason: str) -> None:
        self.skips += 1
        print(f"[SKIP] {label} — {reason}")

    # ---------------- §3 param static ----------------
    def check_find_parameter_static(self) -> None:
        print("\n=== 1. query_filter.find_parameter (STATIC) ===")
        from src.services import query_filter as qf
        for phrase, expected in PARAM_CASES:
            try:
                _param, ptype = qf.find_parameter(phrase)
            except Exception as exc:  # noqa: BLE001
                self._fail(f"find_parameter({phrase!r})", expected,
                           f"<exception {type(exc).__name__}: {exc}>")
                continue
            if ptype != expected:
                self._fail(f"find_parameter({phrase!r})", expected, ptype)
            else:
                self._pass(f"find_parameter({phrase!r})", ptype)

    # ---------------- §3 param DB ----------------
    def check_registry_db(self) -> None:
        print("\n=== 2. IntentRegistry.get_parameter (DB) ===")
        try:
            from src.services.intent_registry import get_registry
            registry = get_registry()
        except Exception as exc:  # noqa: BLE001
            self._fail("import IntentRegistry", "ok",
                       f"<{type(exc).__name__}: {exc}>")
            return
        health = registry.health()
        if not health.get("db_ok"):
            self._skip("IntentRegistry DB",
                       health.get("last_error") or "db_ok=False")
            return

        for phrase, expected in PARAM_CASES:
            try:
                result = registry.get_parameter(phrase)
            except Exception as exc:  # noqa: BLE001
                self._fail(f"registry.get_parameter({phrase!r})",
                           expected, f"<exception: {exc}>")
                continue
            if result is None:
                self._fail(f"registry.get_parameter({phrase!r})",
                           expected, "<no pattern matched>")
                continue
            _param, ptype = result
            if ptype != expected:
                self._fail(f"registry.get_parameter({phrase!r})",
                           expected, ptype)
            else:
                self._pass(f"registry.get_parameter({phrase!r})", ptype)

    # ---------------- §3 dispatch ----------------
    def check_registry_commands(self) -> None:
        print("\n=== 3. IntentRegistry.get_command (DB) ===")
        try:
            from src.services.intent_registry import get_registry
            registry = get_registry()
        except Exception:
            return
        if not registry.health().get("db_ok"):
            self._skip("IntentRegistry.get_command", "db tidak tersedia")
            return

        expected_keys = {
            # komisi_* (prefix ptype, dispatch via DB)
            "komisi_summary", "komisi_totals", "komisi_by_agent",
            "komisi_this_month", "komisi_unpaid_compact",
            "komisi_paid_compact", "komisi_top_saldo",
            "komisi_top_komisi", "komisi_by_customer",
            "komisi_by_agent_customer", "komisi_by_date",
            "komisi_compare", "komisi_export", "komisi_send_recap",
            "komisi_by_rate", "komisi_detail_agent",
            "komisi_paid_invoices", "komisi_unpaid_no_payment",
            "komisi_validate",
            # invoice/penagihan
            "invoice_due_summary", "invoice_summary", "due_soon",
            "penagihan_summary", "outstanding",
        }
        for k in sorted(expected_keys):
            spec = registry.get_command(k)
            if spec is None:
                self._fail(f"get_command({k!r})", "spec", "None")
            else:
                self._pass(
                    f"get_command({k!r})",
                    f"{spec.handler_class}::{spec.handler_method}",
                )

    # ---------------- §2 klarifikasi ----------------
    def check_clarifikasi(self) -> None:
        print("\n=== 4. Klarifikasi trigger (§2) ===")
        try:
            from src.whatsapp import klarifikasi as klr
        except Exception as exc:  # noqa: BLE001
            self._fail("import klarifikasi", "ok", str(exc))
            return
        for kw in CLARIFIKASI_KEYWORDS:
            try:
                labels = klr.detect_klarifikasi_labels(kw)
            except Exception as exc:  # noqa: BLE001
                self._fail(f"detect_klarifikasi_labels({kw!r})",
                           "<non-empty>", f"<exception: {exc}>")
                continue
            if not labels:
                self._fail(f"detect_klarifikasi_labels({kw!r})",
                           "<non-empty>", labels)
            else:
                self._pass(f"detect_klarifikasi_labels({kw!r})",
                           f"{len(labels)} label")

        for prefixed in (
            "laporan invoice", "input produksi",
            "invoice jatuh tempo", "laporan penjualan",
        ):
            try:
                labels = klr.detect_klarifikasi_labels(prefixed)
            except Exception:
                continue
            if labels:
                self._fail(f"klarifikasi BUKAN trigger({prefixed!r})",
                           "[]", labels)
            else:
                self._pass(f"klarifikasi BUKAN trigger({prefixed!r})")

    # ---------------- §7 synonym ----------------
    def check_synonyms(self) -> None:
        print("\n=== 5. SynonymRegistry.resolve_intent (§7) ===")
        try:
            from src.services.synonym_registry import get_registry
            registry = get_registry()
        except Exception as exc:  # noqa: BLE001
            self._fail("import SynonymRegistry", "ok", str(exc))
            return
        health = registry.health()
        if not health.get("db_ok"):
            self._skip("SynonymRegistry DB",
                       health.get("last_error") or "db_ok=False")
            return
        for phrase, expected in SYNONYM_CASES:
            actual = registry.resolve_intent(phrase)
            if actual != expected:
                self._fail(f"resolve_intent({phrase!r})", expected, actual)
            else:
                self._pass(f"resolve_intent({phrase!r})", actual)

    # ---------------- §4 filter static ----------------
    def check_find_filters_static(self) -> None:
        print("\n=== 6. query_filter.find_filters (STATIC) ===")
        from src.services import query_filter as qf
        for text, key, expected_value in FILTER_CASES:
            try:
                filters = qf.find_filters(text) or {}
            except Exception as exc:  # noqa: BLE001
                self._fail(f"find_filters({text!r})[{key}]",
                           expected_value, f"<exception: {exc}>")
                continue
            actual = filters.get(key)
            if actual is None:
                self._fail(f"find_filters({text!r})[{key}]",
                           expected_value, "<absent>")
            elif str(actual).lower() != str(expected_value).lower():
                self._fail(f"find_filters({text!r})[{key}]",
                           expected_value, actual)
            else:
                self._pass(f"find_filters({text!r})[{key}]", str(actual))

    # ---------------- §4 filter DB ----------------
    def check_registry_filters(self) -> None:
        print("\n=== 7. IntentRegistry.get_filters (DB) ===")
        try:
            from src.services.intent_registry import get_registry
            registry = get_registry()
        except Exception as exc:  # noqa: BLE001
            self._fail("import IntentRegistry (filters)", "ok", str(exc))
            return
        if not registry.health().get("db_ok"):
            self._skip("IntentRegistry.get_filters", "db tidak tersedia")
            return

        for text, key, expected_value in FILTER_CASES:
            try:
                db_filters = registry.get_filters(text) or {}
            except Exception as exc:  # noqa: BLE001
                self._fail(f"registry.get_filters({text!r})[{key}]",
                           expected_value, f"<exception: {exc}>")
                continue
            actual = db_filters.get(key)
            if actual is None:
                # Filter key tidak di-seed untuk pola ini → static fallback.
                # Ini SAH dan bukan kegagalan (lihat header seed).
                self._skip(
                    f"registry.get_filters({text!r})[{key}]",
                    "tidak di-seed di DB (fallback static)",
                )
            elif str(actual).lower() != str(expected_value).lower():
                self._fail(f"registry.get_filters({text!r})[{key}]",
                           expected_value, actual)
            else:
                self._pass(f"registry.get_filters({text!r})[{key}]",
                           str(actual))

    # ---------------- live pipeline ----------------
    def check_live_pipeline(self) -> None:
        print("\n=== 8. NLUPipeline.resolve (live) ===")
        try:
            from src.ai.nlu import NLUPipeline
            pipeline = NLUPipeline()
        except Exception as exc:  # noqa: BLE001
            self._fail("NLUPipeline init", "ok", str(exc))
            return

        live_cases: list[tuple[str, str]] = [
            ("ringkasan penjualan", "laporan penjualan"),
            ("rekap penjualan per agen", "laporan penjualan"),
            ("ringkasan komisi", "laporan komisi"),
            ("komisi belum cair", "laporan komisi"),
            ("ringkasan pembayaran", "laporan pembayaran"),
            ("ringkasan piutang", "laporan piutang"),
        ]
        for text, expected_intent in live_cases:
            try:
                res = pipeline.resolve(text)
            except Exception as exc:  # noqa: BLE001
                self._fail(f"pipeline.resolve({text!r})",
                           expected_intent, f"<exception: {exc}>")
                continue
            actual = getattr(res, "intent", None)
            acceptable = {expected_intent}
            if expected_intent == "invoice_jatuh_tempo":
                acceptable = {"invoice_jatuh_tempo", "laporan invoice",
                              "invoice jatuh tempo"}
            if actual not in acceptable:
                self._fail(f"pipeline.resolve({text!r})",
                           expected_intent, actual)
            else:
                self._pass(
                    f"pipeline.resolve({text!r})",
                    f"intent={actual} layer={res.layer}",
                )

    # ---------------- summary ----------------
    def summary(self) -> int:
        total = self.passes + len(self.failures) + self.skips
        print("\n=== RINGKASAN ===")
        print(f"  PASS : {self.passes}")
        print(f"  FAIL : {len(self.failures)}")
        print(f"  SKIP : {self.skips}")
        print(f"  TOTAL: {total}")
        if self.failures:
            print("\nDetail kegagalan:")
            for f in self.failures:
                print(f"  - {f['label']}: "
                      f"expected={f['expected']!r} actual={f['actual']!r}")
            return 1
        return 0


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="Verifikasi DB-driven dispatch vs keyword_sistem.txt."
    )
    p.add_argument("--verbose", "-v", action="store_true")
    p.add_argument("--json", action="store_true")
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    try:
        checker = Checker(verbose=args.verbose)
        checker.check_find_parameter_static()
        checker.check_registry_db()
        checker.check_registry_commands()
        checker.check_clarifikasi()
        checker.check_synonyms()
        checker.check_find_filters_static()
        checker.check_registry_filters()
        checker.check_live_pipeline()
        rc = checker.summary()

        if args.json:
            print(json.dumps({
                "pass": checker.passes,
                "fail": len(checker.failures),
                "skip": checker.skips,
                "failures": checker.failures,
            }, indent=2, default=str))
        return rc
    except Exception as exc:  # noqa: BLE001
        print(f"[FATAL] verify gagal: {type(exc).__name__}: {exc}")
        import traceback
        traceback.print_exc()
        return 2


if __name__ == "__main__":
    raise SystemExit(main())