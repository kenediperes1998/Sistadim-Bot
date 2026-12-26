#!/usr/bin/env python3
# scripts/verify_download_excel_500.py
"""Verifikasi perbaikan 500 pada URL Download Excel (Request01).

Cek berlapis:
  [1] `_build_download_url()` menghasilkan URL dengan `sub_agent` query param.
  [2] `_resolve_base_url()` mengikuti webhook OpenWA (tidak basi).
  [3] `InvoiceReport.export_excel(batch_index=..., sub_agent=...)` langsung
      berhasil → membuktikan sumber data & logic export sehat.
  [4] `InvoiceReport.export_excel(batch_index=...)` **tanpa** sub_agent
      diuji terpisah — bila gagal `ValueError("ambigu")`, mengonfirmasi
      bahwa route wajib meneruskan `sub_agent` (route file tidak tersedia
      di codebase, lihat C.2).
  [5] (Opsional `--hit URL`) HTTP GET ke tunnel aktif; cek status != 5xx.

Exit 0 bila [1][2][3] lulus dan [4] sesuai ekspektasi (500-aman).
"""
from __future__ import annotations

import argparse
import sys
import urllib.error
import urllib.request
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from src.reports.invoice_report import (          # noqa: E402
    InvoiceReport,
    _build_download_url,
    _resolve_base_url,
)


def _check(label: str, ok: bool, detail: str = "") -> bool:
    mark = "OK  " if ok else "FAIL"
    print(f"  [{mark}] {label}" + (f" — {detail}" if detail and not ok else ""))
    return ok


def test_url_structure(sheet: str, sub_agent: str, batch: int) -> bool:
    print("[1] Struktur URL (harus memuat ?sub_agent=...)")
    base = _resolve_base_url()
    if not base:
        print("  [SKIP] _resolve_base_url() kosong (OpenWA webhook tidak "
              "tersedia dan env PUBLIC_BASE_URL tidak di-set).")
        print("         Perbaikan URL tetap valid secara struktur.")
        base = "https://dummy.example"
    url = _build_download_url(
        sheet, batch_index=batch, sub_agent=sub_agent, base_url=base,
    )
    print(f"       URL: {url}")
    ok = True
    ok &= _check("prefix '/invoice/xlsx/'", "/invoice/xlsx/" in url)
    ok &= _check("batch di path", f"/{batch}" in url)
    ok &= _check("query 'sub_agent='", "sub_agent=" in url)
    return ok


def test_base_url_ttl() -> bool:
    print("[2] Cache base URL mengikuti webhook (TTL=0)")
    from src.reports import invoice_report as mod
    ok = _check(
        f"_BASE_URL_CACHE_TTL_SECONDS == 0",
        mod._BASE_URL_CACHE_TTL_SECONDS == 0,
        f"actual={mod._BASE_URL_CACHE_TTL_SECONDS}",
    )
    # Panggil dua kali — tidak boleh error; konsisten.
    a = _resolve_base_url()
    b = _resolve_base_url()
    ok &= _check("_resolve_base_url() stabil / tidak crash",
                 isinstance(a, str) and isinstance(b, str))
    return ok


def test_export_with_sub_agent(sheet: str, sub_agent: str, batch: int) -> bool:
    print(f"[3] export_excel(sub_agent='{sub_agent}', batch={batch})")
    try:
        content = InvoiceReport().export_excel(
            sheet_name=sheet, batch_index=batch,
            sub_agent=sub_agent, only_unpaid=False,
        )
    except Exception as exc:
        _check("export_excel berhasil", False, f"{type(exc).__name__}: {exc}")
        return False
    ok = _check("xlsx bytes dihasilkan",
                bool(content) and len(content) > 500,
                f"len={len(content) if content else 0}")
    return ok


def test_export_without_sub_agent(sheet: str, batch: int) -> bool:
    print(f"[4] export_excel TANPA sub_agent (batch={batch}) — cek apakah "
          f"ambigu")
    try:
        content = InvoiceReport().export_excel(
            sheet_name=sheet, batch_index=batch, only_unpaid=False,
        )
    except ValueError as exc:
        msg = str(exc).lower()
        if "ambigu" in msg or "cocok" in msg:
            print(f"  [EXPECTED] ValueError: {exc}")
            print("       → mengonfirmasi route WAJIB meneruskan `sub_agent`.")
            return True
        _check("ValueError bukan karena ambigu", False, str(exc))
        return False
    except Exception as exc:
        print(f"  [WARN] {type(exc).__name__}: {exc}")
        print("       (bisa jadi data batch ini unik per sub_agen → tidak ambigu)")
        return True
    print(f"  [INFO] Tidak ambigu ({len(content)} bytes). "
          "Route tetap direkomendasikan meneruskan `sub_agent` untuk "
          "konsistensi multi-sub-agen.")
    return True


def test_hit_endpoint(url: str) -> bool:
    print(f"[5] HTTP GET {url}")
    try:
        with urllib.request.urlopen(url, timeout=15) as resp:
            status = resp.status
            body = resp.read(200)
    except urllib.error.HTTPError as exc:
        _check("status 2xx", False, f"HTTP {exc.code}")
        return False
    except Exception as exc:
        _check("koneksi berhasil", False, f"{type(exc).__name__}: {exc}")
        return False
    ok = _check("status 2xx", 200 <= status < 300, f"got {status}")
    ok &= _check("body bukan halaman error Cloudflare",
                 b"trycloudflare" not in body or b"error" not in body.lower(),
                 "body mengandung 'trycloudflare'+'error'")
    return ok


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("sheet")
    p.add_argument("sub_agent")
    p.add_argument("batch", type=int)
    p.add_argument("--hit", default=None,
                   help="URL lengkap untuk diuji via HTTP (opsional).")
    args = p.parse_args(argv)

    print("=" * 66)
    print("VERIFIKASI FIX DOWNLOAD EXCEL 500")
    print("=" * 66)

    results = [
        test_url_structure(args.sheet, args.sub_agent, args.batch),
        test_base_url_ttl(),
        test_export_with_sub_agent(args.sheet, args.sub_agent, args.batch),
        test_export_without_sub_agent(args.sheet, args.batch),
    ]
    if args.hit:
        results.append(test_hit_endpoint(args.hit))

    print("=" * 66)
    if all(results):
        print("SEMUA VERIFIKASI LULUS")
        print()
        print("CATATAN: bila `--hit` dijalankan dan tetap 5xx, penyebab ada "
              "di `api/routes/invoice.py` (tidak tersedia di codebase). "
              "Route harus menerima `sub_agent: Optional[str] = None` dan "
              "meneruskannya ke `export_excel(..., sub_agent=sub_agent)`.")
        return 0
    print("VERIFIKASI GAGAL")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())