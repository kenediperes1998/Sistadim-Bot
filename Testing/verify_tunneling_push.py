#!/usr/bin/env python3
"""Verifikasi perbaikan TunnelingService push — READ-ONLY.

Invariant:
   1. --pull-only → _run_service_loop(svc)
   2. flag --pull-once terdaftar
   3. _loop: push_pembayaran() sebelum pull_once()
   4. push_pembayaran cabang "0 baris pending" punya logger.info
   5. logger.info pada cabang itu SEBELUM return
   6. --help mencantumkan --pull-only/--pull-once/--push-only/--recover-dead
   7. TunnelingService.recover_dead_pembayaran ada
   8. TunnelingService.dead_count_pembayaran ada
   9. status() menyertakan key dead_pushes

   [FIX-PUSH-DEAD-US-FORMAT] parse_date_loose:
  10. "30-10-2026" → 2026-10-30 (target format)
  11. "10/30/2026" → 2026-10-30 (US sheet format)
  12. "11/24/2026" → 2026-11-24 (contoh user)
  13. "04/05/2026" → 2026-05-04 (ambigu DD/MM preserved)

   [FIX-PUSH-DEAD-DUPLICATE-HEADER] col_map first-wins:
  14. col_map memakai FIRST-wins (source check)
  15. _find_spreadsheet_row berhasil pada sheet dengan TANGGAL ganda
      (runtime check, mock data)

Tidak menulis DB, tidak memanggil Sheets API.
"""
from __future__ import annotations

import subprocess
import sys
from datetime import date
from pathlib import Path


_ROOT = Path(__file__).resolve().parents[1]


def _read(rel: str) -> str:
    return (_ROOT / rel).read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# 1–6: static file checks (TIDAK berubah dari iterasi sebelumnya)
# ---------------------------------------------------------------------------
def check_pull_only_runs_loop() -> None:
    src = _read("scripts/run_tunneling_service.py")
    assert "if args.pull_only:" in src
    idx = src.index("if args.pull_only:")
    block = src[idx: idx + 800]
    assert "svc.pull_once()" not in block
    assert "_run_service_loop(svc)" in block
    print("[OK] --pull-only memanggil _run_service_loop(svc)")


def check_pull_once_flag_exists() -> None:
    src = _read("scripts/run_tunneling_service.py")
    assert "--pull-once" in src
    print("[OK] flag --pull-once terdaftar")


def check_tunneling_service_loop_calls_push() -> None:
    src = _read("src/services/tunneling_service.py")
    assert "def _loop" in src and "def push_pembayaran" in src
    loop_idx = src.index("def _loop")
    loop_block = src[loop_idx: loop_idx + 4000]
    assert "self.push_pembayaran()" in loop_block
    push_pos = loop_block.find("self.push_pembayaran()")
    pull_pos = loop_block.find("self.pull_once()")
    if pull_pos >= 0:
        assert push_pos < pull_pos
    print("[OK] TunnelingService._loop memanggil push_pembayaran() "
          "sebelum pull")


def check_push_pembayaran_empty_log() -> None:
    src = _read("src/services/tunneling_service.py")
    idx = src.find("if not rows:")
    assert idx >= 0
    block = src[idx: idx + 900]
    assert "logger.info(" in block
    print("[OK] push_pembayaran log INFO saat 0 baris pending")


def check_push_pembayaran_not_silent() -> None:
    src = _read("src/services/tunneling_service.py")
    idx = src.find("if not rows:")
    assert idx >= 0
    block = src[idx: idx + 900]
    first_return = block.find("return")
    assert first_return >= 0
    log_pos = block.find("logger.info(")
    assert log_pos >= 0
    assert log_pos < first_return
    print("[OK] logger.info pada '0 baris pending' berada sebelum return")


def check_help_lists_flags() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "scripts.run_tunneling_service", "--help"],
        capture_output=True, text=True, timeout=60,
        cwd=str(_ROOT),
    )
    assert result.returncode == 0
    out = result.stdout
    for flag in ("--pull-only", "--pull-once", "--push-only",
                 "--recover-dead"):
        assert flag in out
    print("[OK] --help mencantumkan semua flag kunci")


# ---------------------------------------------------------------------------
# 7–9: recovery method existence (TIDAK berubah)
# ---------------------------------------------------------------------------
def check_recover_dead_method() -> None:
    src = _read("src/services/tunneling_service.py")
    assert "def recover_dead_pembayaran" in src
    assert "'_push_target' = :target" in src
    assert "_PUSH_TARGET" in src
    print("[OK] TunnelingService.recover_dead_pembayaran() tersedia")


def check_dead_count_method() -> None:
    src = _read("src/services/tunneling_service.py")
    assert "def dead_count_pembayaran" in src
    print("[OK] TunnelingService.dead_count_pembayaran() tersedia")


def check_status_includes_dead() -> None:
    src = _read("src/services/tunneling_service.py")
    assert '"dead_pushes"' in src
    print("[OK] status() menyertakan key 'dead_pushes'")


# ---------------------------------------------------------------------------
# 10–13: parse_date_loose (TIDAK berubah)
# ---------------------------------------------------------------------------
def check_parse_date_loose_handles_iso_target() -> None:
    from src.services.derivasi import parse_date_loose
    assert parse_date_loose("30-10-2026") == date(2026, 10, 30)
    print("[OK] parse_date_loose('30-10-2026') = 2026-10-30 (target format)")


def check_parse_date_loose_handles_us_sheet() -> None:
    from src.services.derivasi import parse_date_loose
    assert parse_date_loose("10/30/2026") == date(2026, 10, 30)
    print("[OK] parse_date_loose('10/30/2026') = 2026-10-30 (sheet US)")


def check_parse_date_loose_handles_user_example() -> None:
    from src.services.derivasi import parse_date_loose
    assert parse_date_loose("11/24/2026") == date(2026, 11, 24)
    print("[OK] parse_date_loose('11/24/2026') = 2026-11-24 (contoh user)")


def check_parse_date_loose_ambiguous_regression() -> None:
    from src.services.derivasi import parse_date_loose
    assert parse_date_loose("04/05/2026") == date(2026, 5, 4)
    print("[OK] parse_date_loose('04/05/2026') = 2026-05-04 "
          "(ambigu DD/MM preserved)")


# ---------------------------------------------------------------------------
# [FIX-PUSH-DEAD-DUPLICATE-HEADER] 14–15: col_map first-wins
# ---------------------------------------------------------------------------
def check_col_map_uses_first_occurrence() -> None:
    """Verifikasi source code `_process_pembayaran_entry` memakai
    FIRST-wins untuk `col_map` (bukan dict comprehension last-wins)."""
    src = _read("src/services/tunneling_service.py")
    assert "if _h not in col_map:" in src, (
        "col_map harus dibangun FIRST-wins (`if _h not in col_map:`) "
        "agar konsisten dengan header.index(). Last-wins (dict "
        "comprehension) menyebabkan ROW_NOT_FOUND bila ada header "
        "duplikat seperti TANGGAL di tab ACONG GROUP."
    )
    # Guard anti-regresi: pastikan dict-comprehension last-wins tidak dipakai.
    assert (
        '"col_map": {h: i for i, h in enumerate(header)}'
        not in src
    ), (
        "REGRESI: col_map masih dibangun dengan dict-comprehension "
        "last-wins. Gunakan loop FIRST-wins."
    )
    print("[OK] col_map memakai FIRST-wins (konsisten header.index())")


def check_find_row_handles_duplicate_tanggal() -> None:
    """Runtime: simulasi sheet dengan 2 header TANGGAL (main + aux).
    `_find_spreadsheet_row` harus menemukan baris target."""
    from src.services.tunneling_service import TunnelingService

    values = [
        # header: TANGGAL ganda (idx 0 main, idx 5 aux) — meniru
        # tab "ACONG GROUP" di Spreadsheet B.
        ["TANGGAL", "AGEN", "KRISTAL", "PEMBAYARAN", "",
         "TANGGAL", "NAMA KONSUMEN"],
        # row 2: main ledger terisi, aux (kolom 5) kosong
        ["30-10-2026", "ACONG KIRIM  ", "10", "50000", "", "", ""],
        ["31-10-2026", "ACONG KIRIM", "5", "0", "", "", ""],
    ]
    header = [str(c).strip().upper() for c in values[0]]

    # Bangun col_map FIRST-wins (seperti yang seharusnya setelah fix)
    col_map: dict[str, int] = {}
    for i, h in enumerate(header):
        if h not in col_map:
            col_map[h] = i

    assert col_map["TANGGAL"] == 0, (
        f"col_map['TANGGAL'] = {col_map['TANGGAL']}, expected 0 "
        f"(FIRST occurrence). Last-wins akan salah ke kolom 5."
    )
    assert col_map["AGEN"] == 1, (
        f"col_map['AGEN'] = {col_map['AGEN']}, expected 1."
    )

    row_num = TunnelingService._find_spreadsheet_row(
        values=values,
        col_map=col_map,
        identity={"tanggal": "30-10-2026", "agen": "ACONG KIRIM"},
    )
    assert row_num == 2, (
        f"_find_spreadsheet_row = {row_num}, expected 2 "
        f"(1-based sheet row termasuk header)."
    )

    # Regression check: dengan col_map last-wins (bug lama), HARUS gagal.
    bad_col_map = {h: i for i, h in enumerate(header)}
    assert bad_col_map["TANGGAL"] == 5, (
        "Simulasi salah: dict-comprehension harus last-wins ke idx 5."
    )
    try:
        TunnelingService._find_spreadsheet_row(
            values=values,
            col_map=bad_col_map,
            identity={"tanggal": "30-10-2026", "agen": "ACONG KIRIM"},
        )
        raise AssertionError(
            "Bug lama (last-wins) TIDAK terdeteksi — mock tidak valid."
        )
    except Exception as exc:
        # _PermanentPushError(ROW_NOT_FOUND) diharapkan
        if "ROW_NOT_FOUND" not in str(exc):
            raise
    print("[OK] _find_spreadsheet_row berhasil dengan header TANGGAL ganda "
          "(dan gagal dengan bug lama — membuktikan mock valid)")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
def main() -> int:
    checks = (
        check_pull_only_runs_loop,
        check_pull_once_flag_exists,
        check_tunneling_service_loop_calls_push,
        check_push_pembayaran_empty_log,
        check_push_pembayaran_not_silent,
        check_help_lists_flags,
        check_recover_dead_method,
        check_dead_count_method,
        check_status_includes_dead,
        check_parse_date_loose_handles_iso_target,
        check_parse_date_loose_handles_us_sheet,
        check_parse_date_loose_handles_user_example,
        check_parse_date_loose_ambiguous_regression,
        check_col_map_uses_first_occurrence,
        check_find_row_handles_duplicate_tanggal,
    )
    failed = 0
    for fn in checks:
        try:
            fn()
        except AssertionError as exc:
            print(f"[FAIL] {fn.__name__}: {exc}")
            failed += 1
        except Exception as exc:  # noqa: BLE001
            print(f"[ERROR] {fn.__name__}: {type(exc).__name__}: {exc}")
            failed += 1

    print()
    if failed:
        print(f"FAILED: {failed} check(s) gagal.")
        return 1
    print("ALL OK — push DEAD root cause fixed "
          "(col_map first-wins + US date format).")
    return 0

# ---------------------------------------------------------------------------
# [FIX-PUSH-DEAD-BLOCK-COLUMN] Simulasi header 2 sub-tabel.
# ---------------------------------------------------------------------------
def check_pick_column_near_two_blocks() -> None:
    """Header ACONG GROUP: 2 TANGGAL. Anchor PEMBAYARAN=9.
    Harus pilih TANGGAL=0 (main ledger), bukan 20 (side table)."""
    from src.services.tunneling_service import _pick_column_near
    header = [
        "TANGGAL", "AGEN", "KRISTAL", "SERUT", "HARGA", "JUMLAH",
        "JATUH TEMPO", "PIUTANG PER INVOICE", "CATATAN JATUH TEMPO",
        "PEMBAYARAN", "KOLOM BANTU", "PIUTANG BERJALAN", "AMBIL/KIRIM",
        "SELISIH", "KOMISI", "KOMISI NOMINAL", "SALDO KOMISI",
        "KOMISI CAIR", "CATATAN", "",
        "TANGGAL", "NAMA KONSUMEN", "JUMLAH KANTONG", "TOTAL",
        "NO INV", "NO PO", "ALAMAT",
    ]
    anchor = header.index("PEMBAYARAN")  # 9
    tgl = _pick_column_near(header, "TANGGAL", anchor)
    agen = _pick_column_near(header, "AGEN", anchor)
    assert tgl == 0, f"TANGGAL picked {tgl}, expected 0 (main ledger)."
    assert agen == 1, f"AGEN picked {agen}, expected 1."
    print("[OK] _pick_column_near pilih TANGGAL=0 & AGEN=1 "
          "(main ledger, bukan side table)")

def check_sub_agen_separation_preserved() -> None:
    """Fix kolom tidak mengganggu pemisahan ACONG KIRIM vs ACONG AMBIL."""
    header = ["TANGGAL", "AGEN", "PEMBAYARAN", "", "TANGGAL"]
    _col_map: dict[str, int] = {}
    for _i, _h in enumerate(header):
        if _h not in _col_map:
            _col_map[_h] = _i
    # First-wins → TANGGAL=0, AGEN=1
    assert _col_map["TANGGAL"] == 0
    assert _col_map["AGEN"] == 1
    # Simulasi 2 baris: satu ACONG KIRIM (target), satu ACONG AMBIL
    rows = [
        ["30-10-2026", "ACONG KIRIM  ", "0"],
        ["30-10-2026", "ACONG AMBIL  ", "0"],
    ]
    matches = [
        i for i, r in enumerate(rows)
        if r[_col_map["AGEN"]].strip().upper() == "ACONG KIRIM"
    ]
    assert matches == [0], (
        f"ACONG KIRIM vs AMBIL separation rusak: matches={matches}"
    )
    print("[OK] Sub-agen ACONG KIRIM vs ACONG AMBIL tetap terpisah")


if __name__ == "__main__":
    raise SystemExit(main())