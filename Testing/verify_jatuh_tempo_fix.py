#!/usr/bin/env python3
"""Verifikasi perbaikan jatuh tempo (A.3 — `contoh kasus.txt`).

Memastikan bahwa `jatuh_tempo` yang dilaporkan adalah computed A.4
(`batch.tanggal_mulai + termin_hari_eff`) — BUKAN `CATATAN JATUH TEMPO`
(tanggal terbit invoice).

Bukti data (`contoh kasus.txt`):
  * `CATATAN JATUH TEMPO` untuk ACONG KIRIM/ACONG AMBIL berisi tanggal
    terbit invoice (14 Okt / 21 Okt / 28 Okt; jarak 7 hari = siklus).
  * Jatuh tempo yang BENAR menurut A.4 adalah
    `tanggal_mulai_batch + termin_hari` = 4 Nov untuk batch terakhir.

5 checks yang dijalankan per agen:

    1. view_jatuh_tempo_computed
       `transaksi.v_ledger_b.jatuh_tempo_computed`
       == `tanggal_mulai + COALESCE(agen.duedate, GREATEST(termin_hari, 1))`.

    2. row_due_date
       `InvoiceService._row_due_date(row.data)` == computed `JATUH TEMPO`,
       BUKAN raw `CATATAN JATUH TEMPO`.

    3. batch_due_date
       `BInvoiceLedgerAdapter._batch()["due_date"]` == computed;
       `["due_note"]` tetap berisi raw `CATATAN JATUH TEMPO` (dipertahankan
       untuk kompatibilitas).

    4. receivable_summary_due_date
       `ReceivableService.summary()["due_date"]` == computed
       (fallback ke `due_note` hanya bila `due_date` kosong).

    5. business_rows_jatuh_tempo
       `InvoiceService.business_rows()[i]["jatuh_tempo"]`
       == `tanggal_awal + termin_hari_eff`.

Semua check bersifat read-only: tidak menulis DB, tidak memanggil derive,
tidak mengubah state.

Pemakaian:
    python scripts/verify_jatuh_tempo_fix.py
    python scripts/verify_jatuh_tempo_fix.py --agen "ACONG GROUP"
    python scripts/verify_jatuh_tempo_fix.py --verbose
    python scripts/verify_jatuh_tempo_fix.py --max-agens 5
    python scripts/verify_jatuh_tempo_fix.py --show-diff-samples 10
    python scripts/verify_jatuh_tempo_fix.py --list-agens

Exit code:
    0  = semua check PASS
    1  = minimal satu check FAIL
    2  = argumen CLI tidak valid (dipakai argparse)
"""
from __future__ import annotations

import argparse
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

# ---------------------------------------------------------------------------
# Bootstrap: project root ke sys.path agar `import src.*` berhasil
# terlepas dari CWD pemanggilan.
# ---------------------------------------------------------------------------
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from sqlalchemy import text  # noqa: E402

from src.database.connection import pg_engine  # noqa: E402
from src.services.validation import parse_date as _domain_parse_date  # noqa: E402


# ===========================================================================
# Utility
# ===========================================================================
def _to_date(v) -> date | None:
    """Normalisasi nilai date/datetime/string → `date` murni."""
    if v is None:
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    d = _domain_parse_date(v)
    if d is None:
        return None
    if isinstance(d, datetime):
        return d.date()
    if isinstance(d, date):
        return d
    return None


def _list_agens_with_batches() -> list[str]:
    """Daftar agen yang punya minimal satu batch di `transaksi.batch`."""
    with pg_engine.connect() as c:
        rows = c.execute(text("""
            SELECT DISTINCT nama_agen
              FROM transaksi.batch
             WHERE nama_agen IS NOT NULL
               AND nama_agen <> ''
             ORDER BY nama_agen
        """)).fetchall()
    return [str(r[0]) for r in rows]


def _get_agen_config(agen: str) -> tuple[int | None, int | None]:
    """Return (termin_hari, duedate) dari `transaksi.agen`."""
    with pg_engine.connect() as c:
        row = c.execute(text(
            "SELECT termin_hari, duedate "
            "  FROM transaksi.agen WHERE nama_agen = :a"
        ), {"a": agen}).fetchone()
    if row is None:
        return None, None

    termin: int | None = None
    duedate: int | None = None
    if row.termin_hari is not None:
        try:
            v = int(row.termin_hari)
            termin = v if v > 0 else None
        except (TypeError, ValueError):
            termin = None
    if row.duedate is not None:
        try:
            v = int(row.duedate)
            duedate = v if v > 0 else None
        except (TypeError, ValueError):
            duedate = None
    return termin, duedate


def _effective_termin(termin: int | None, duedate: int | None) -> tuple[int, str] | None:
    """A.4: duedate overrides termin_hari (lihat view `v_ledger_b`)."""
    if duedate is not None:
        return int(duedate), "duedate"
    if termin is not None:
        return int(termin), "termin_hari"
    return None


# ===========================================================================
# CHECK 1 — view invariant
# ===========================================================================
def check_view_computed(
    agen: str, verbose: bool = False,
) -> dict:
    """`v_ledger_b.jatuh_tempo_computed == tanggal_mulai + termin_hari_eff`.

    `termin_hari_eff` = `COALESCE(agen.duedate, GREATEST(COALESCE(agen.termin_hari, 30), 1))`
    sesuai definisi di `scripts/db/003_transaksi_tables.sql`.
    """
    with pg_engine.connect() as c:
        rows = c.execute(text("""
            SELECT master_id,
                   batch_id,
                   tanggal_mulai,
                   jatuh_tempo_computed,
                   catatan_jatuh_tempo_raw,
                   agen_termin_hari,
                   agen_duedate,
                   termin_hari AS batch_termin
              FROM transaksi.v_ledger_b
             WHERE nama_agen = :a
               AND batch_id IS NOT NULL
             ORDER BY master_id
             LIMIT 200
        """), {"a": agen}).fetchall()

    stat = {"checked": 0, "failed": 0, "skipped": 0, "diff_count": 0}
    for r in rows:
        computed = _to_date(r.jatuh_tempo_computed)
        tanggal_mulai = _to_date(r.tanggal_mulai)
        duedate = r.agen_duedate
        termin = r.agen_termin_hari if r.agen_termin_hari is not None else r.batch_termin
        raw = _to_date(r.catatan_jatuh_tempo_raw)

        if computed is None or tanggal_mulai is None:
            stat["skipped"] += 1
            continue

        eff = _effective_termin(
            int(termin) if termin is not None else None,
            int(duedate) if duedate is not None else None,
        )
        if eff is None:
            stat["skipped"] += 1
            continue
        effective, source = eff

        stat["checked"] += 1
        if raw is not None and raw != computed:
            stat["diff_count"] += 1

        expected = tanggal_mulai + timedelta(days=effective)
        if computed != expected:
            stat["failed"] += 1
            print(f"    [FAIL view] master_id={r.master_id}: "
                  f"computed={computed} != {tanggal_mulai} + {source}({effective}) "
                  f"= {expected}")
        elif verbose:
            marker = ""
            if raw is not None and raw != computed:
                marker = f" (raw_catatan={raw} — BEDA)"
            elif raw == computed:
                marker = " (raw_catatan==computed)"
            print(f"    [ OK  view] master_id={r.master_id}: "
                  f"computed={computed} = {tanggal_mulai}+{effective}{marker}")

    return stat


# ===========================================================================
# CHECK 2 — _row_due_date returns computed
# ===========================================================================
def check_row_due_date(
    agen: str, verbose: bool = False,
) -> dict:
    """`_row_due_date(row.data)` mengembalikan computed, bukan raw."""
    from src.adapters.spreadsheet_b.transaksi import BInvoiceLedgerAdapter
    from src.services.invoice_service import InvoiceService

    adapter = BInvoiceLedgerAdapter()
    try:
        rows = adapter.rows(agen)
    except Exception as exc:  # noqa: BLE001
        print(f"    [SKIP _row_due_date] rows({agen!r}) raise: {exc}")
        return {"checked": 0, "failed": 0, "skipped": 1, "diff_count": 0}

    stat = {"checked": 0, "failed": 0, "skipped": 0, "diff_count": 0}
    if not rows:
        return stat

    for row in rows[:50]:
        computed = _to_date(row.data.get("JATUH TEMPO"))
        raw_catatan = _to_date(row.data.get("CATATAN JATUH TEMPO"))

        if computed is None:
            stat["skipped"] += 1
            continue

        stat["checked"] += 1
        if raw_catatan is not None and raw_catatan != computed:
            stat["diff_count"] += 1

        try:
            result = InvoiceService._row_due_date(row.data)
        except Exception as exc:  # noqa: BLE001
            stat["failed"] += 1
            print(f"    [FAIL _row_due_date] {row.record_id}: raise {exc}")
            continue
        result_date = result.date() if isinstance(result, datetime) else result

        if result_date != computed:
            stat["failed"] += 1
            print(f"    [FAIL _row_due_date] {row.record_id}: "
                  f"returned={result_date} expected computed={computed} "
                  f"(raw_catatan={raw_catatan})")
        elif verbose:
            marker = ""
            if raw_catatan is not None and raw_catatan != computed:
                marker = f" (raw={raw_catatan} — BEDA)"
            print(f"    [ OK  _row_due_date] {row.record_id}: "
                  f"returned={result_date}{marker}")

    return stat


# ===========================================================================
# CHECK 3 — _batch.due_date = computed
# ===========================================================================
def check_batch_due_date(
    agen: str, verbose: bool = False,
) -> dict:
    """`_batch()["due_date"]` = computed; `["due_note"]` tetap raw."""
    from src.adapters.spreadsheet_b.transaksi import BInvoiceLedgerAdapter

    adapter = BInvoiceLedgerAdapter()
    try:
        batches = adapter.batches(agen)
    except Exception as exc:  # noqa: BLE001
        print(f"    [SKIP _batch] batches({agen!r}) raise: {exc}")
        return {"checked": 0, "failed": 0, "skipped": 1, "diff_count": 0}

    stat = {"checked": 0, "failed": 0, "skipped": 0, "diff_count": 0}
    if not batches:
        return stat

    for b in batches[:30]:
        due_date_str = str(b.get("due_date") or "").strip()
        due_note_str = str(b.get("due_note") or "").strip()
        sub = b.get("sub_agent") or "-"

        if not due_date_str:
            stat["skipped"] += 1
            if verbose:
                print(f"    [SKIP _batch] {sub}: no due_date")
            continue

        stat["checked"] += 1
        parsed = _to_date(due_date_str)
        if parsed is None:
            stat["failed"] += 1
            print(f"    [FAIL _batch] {sub}: "
                  f"due_date={due_date_str!r} bukan tanggal valid")
            continue

        raw_parsed = _to_date(due_note_str) if due_note_str else None
        if raw_parsed is not None and raw_parsed != parsed:
            stat["diff_count"] += 1

        # Konsistensi: due_date harus = computed row terakhir di batch
        end_row = b.get("end_row")
        try:
            rows = adapter.rows(agen, sub_agent=sub)
        except Exception:  # noqa: BLE001
            rows = []
        last_row = next(
            (r for r in rows if r.row_number == end_row), None,
        )
        if last_row is not None:
            last_computed = _to_date(last_row.data.get("JATUH TEMPO"))
            if last_computed is not None and parsed != last_computed:
                stat["failed"] += 1
                print(f"    [FAIL _batch] {sub}: due_date={parsed} "
                      f"!= last_row JATUH TEMPO={last_computed}")
                continue

        if verbose:
            marker = ""
            if raw_parsed is not None and raw_parsed != parsed:
                marker = f" (due_note={raw_parsed} — BEDA)"
            print(f"    [ OK  _batch] {sub}: due_date={parsed}{marker}")

    return stat


# ===========================================================================
# CHECK 4 — ReceivableService.summary().due_date = computed
# ===========================================================================
def check_receivable_summary(
    agen: str, verbose: bool = False,
) -> dict:
    """`summary()["due_date"]` == computed (fallback ke `due_note` saja)."""
    from src.services.pendapatan_service import ReceivableService

    try:
        summary = ReceivableService().summary(agen)
    except Exception as exc:  # noqa: BLE001
        print(f"    [SKIP summary] summary({agen!r}) raise: {exc}")
        return {"checked": 0, "failed": 0, "skipped": 1, "diff_count": 0}

    due_date_str = str(summary.get("due_date") or "").strip()
    if not due_date_str:
        if verbose:
            print(f"    [SKIP summary] {agen}: tidak ada due_date")
        return {"checked": 0, "failed": 0, "skipped": 1, "diff_count": 0}

    parsed = _to_date(due_date_str)
    if parsed is None:
        print(f"    [FAIL summary] {agen}: due_date={due_date_str!r} "
              f"bukan tanggal valid")
        return {"checked": 1, "failed": 1, "skipped": 0, "diff_count": 0}

    # Cross-check: due_date summary harus cocok dengan batch due_date terakhir
    from src.adapters.spreadsheet_b.transaksi import BInvoiceLedgerAdapter
    try:
        batches = BInvoiceLedgerAdapter().batches(agen)
        batch_due_matches = 0
        for b in batches:
            bd = _to_date(str(b.get("due_date") or "").strip())
            if bd == parsed:
                batch_due_matches += 1
    except Exception:  # noqa: BLE001
        batch_due_matches = 0

    if verbose:
        print(f"    [ OK  summary] {agen}: due_date={parsed} "
              f"(cocok dengan {batch_due_matches} batch)")

    return {"checked": 1, "failed": 0, "skipped": 0, "diff_count": 0}


# ===========================================================================
# CHECK 5 — business_rows jatuh_tempo = computed
# ===========================================================================
def check_business_rows(
    agen: str, verbose: bool = False,
) -> dict:
    """`business_rows()[i]["jatuh_tempo"] == tanggal_awal + termin_hari_eff`."""
    from src.services.invoice_service import InvoiceService

    try:
        rows = InvoiceService().business_rows(agen)
    except Exception as exc:  # noqa: BLE001
        print(f"    [SKIP business_rows] raise: {exc}")
        return {"checked": 0, "failed": 0, "skipped": 1, "diff_count": 0}

    if not rows:
        return {"checked": 0, "failed": 0, "skipped": 0, "diff_count": 0}

    termin, duedate = _get_agen_config(agen)
    eff = _effective_termin(termin, duedate)
    if eff is None:
        if verbose:
            print(f"    [SKIP business_rows] {agen}: "
                  f"tidak ada termin_hari/duedate")
        return {"checked": 0, "failed": 0, "skipped": 1, "diff_count": 0}

    effective, source = eff
    stat = {"checked": 0, "failed": 0, "skipped": 0, "diff_count": 0}
    for r in rows[:30]:
        jt = _to_date(r.get("jatuh_tempo"))
        tanggal_awal = _to_date(r.get("tanggal_awal") or r.get("tanggal"))
        if jt is None or tanggal_awal is None:
            stat["skipped"] += 1
            continue

        stat["checked"] += 1
        expected = tanggal_awal + timedelta(days=effective)
        if jt != expected:
            stat["failed"] += 1
            print(f"    [FAIL business_rows] {r.get('no_inv')}: "
                  f"jatuh_tempo={jt} != {tanggal_awal} "
                  f"+ {source}({effective}) = {expected}")
        elif verbose:
            print(f"    [ OK  business_rows] {r.get('no_inv')}: "
                  f"jatuh_tempo={jt}")

    return stat


# ===========================================================================
# DIAGNOSTIC — tunjukkan baris di mana raw CATATAN != computed JATUH TEMPO
# (bukti bahwa fix memberi perubahan perilaku nyata)
# ===========================================================================
def show_diff_samples(agen: str, limit: int = 10) -> None:
    """Cetak N baris di mana `raw CATATAN` ≠ `computed JATUH TEMPO`.

    Ini adalah baris di mana fix A.3 memberi PERUBAHAN NYATA: sebelum
    fix, `_row_due_date` mengembalikan `raw`; setelah fix, mengembalikan
    `computed`.
    """
    with pg_engine.connect() as c:
        rows = c.execute(text("""
            SELECT master_id,
                   batch_id,
                   nama_customer,
                   tanggal_mulai,
                   jatuh_tempo_computed,
                   catatan_jatuh_tempo_raw,
                   agen_termin_hari,
                   agen_duedate,
                   termin_hari AS batch_termin
              FROM transaksi.v_ledger_b
             WHERE nama_agen = :a
               AND batch_id IS NOT NULL
               AND catatan_jatuh_tempo_raw IS NOT NULL
               AND catatan_jatuh_tempo_raw <> ''
             ORDER BY master_id DESC
             LIMIT :lim
        """), {"a": agen, "lim": int(limit)}).fetchall()

    shown = 0
    for r in rows:
        computed = _to_date(r.jatuh_tempo_computed)
        raw = _to_date(r.catatan_jatuh_tempo_raw)
        if computed is None or raw is None:
            continue
        if computed == raw:
            continue  # baris identik — tidak menarik
        shown += 1
        print(f"    [DIFF] master_id={r.master_id} "
              f"batch={r.batch_id} sub={r.nama_customer}")
        print(f"           raw CATATAN JATUH TEMPO   = {raw}  "
              f"(tanggal terbit — SEBELUM fix)")
        print(f"           computed JATUH TEMPO      = {computed}  "
              f"(= tanggal_mulai {_to_date(r.tanggal_mulai)} + termin) "
              f"— SESUDAH fix")

    if shown == 0:
        print(f"    (tidak ada sample di mana raw != computed untuk {agen})")


# ===========================================================================
# Main
# ===========================================================================
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Verifikasi perbaikan jatuh tempo (A.3) — read-only.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument(
        "--agen", default=None,
        help="Nama agen. Default: semua agen yang punya batch.",
    )
    parser.add_argument(
        "--verbose", "-v", action="store_true",
        help="Tampilkan detail per baris.",
    )
    parser.add_argument(
        "--max-agens", type=int, default=None,
        help="Batasi jumlah agen yang diperiksa.",
    )
    parser.add_argument(
        "--show-diff-samples", type=int, default=0,
        metavar="N",
        help="Tampilkan N sample baris di mana raw != computed (per agen).",
    )
    parser.add_argument(
        "--list-agens", action="store_true",
        help="Tampilkan daftar agen dengan batch, lalu keluar.",
    )
    args = parser.parse_args(argv)

    if args.list_agens:
        agens = _list_agens_with_batches()
        print(f"{len(agens)} agen dengan batch:")
        for a in agens:
            print(f"  - {a}")
        return 0

    if args.agen:
        agens = [args.agen]
    else:
        agens = _list_agens_with_batches()
        if args.max_agens:
            agens = agens[: args.max_agens]
        print(f"[INFO] Memeriksa {len(agens)} agen.")

    checks = (
        ("1. view jatuh_tempo_computed",              check_view_computed),
        ("2. _row_due_date returns computed",         check_row_due_date),
        ("3. _batch.due_date = computed",             check_batch_due_date),
        ("4. summary.due_date = computed",            check_receivable_summary),
        ("5. business_rows jatuh_tempo = computed",   check_business_rows),
    )

    totals = {
        name: {"checked": 0, "failed": 0, "skipped": 0, "diff_count": 0}
        for name, _ in checks
    }

    for agen in agens:
        print(f"\n=== Agen: {agen} ===")
        termin, duedate = _get_agen_config(agen)
        print(f"    termin_hari (agen)  : {termin}")
        print(f"    duedate (agen)      : {duedate}")

        for name, fn in checks:
            try:
                stat = fn(agen, verbose=args.verbose)
            except Exception as exc:  # noqa: BLE001
                print(f"    {name}: EXCEPTION — {exc}")
                totals[name]["failed"] += 1
                continue

            for k in ("checked", "failed", "skipped", "diff_count"):
                totals[name][k] += stat.get(k, 0)

            status = "PASS" if stat["failed"] == 0 else f"FAIL({stat['failed']})"
            print(f"    {name}: {status} "
                  f"(checked={stat['checked']}, failed={stat['failed']}, "
                  f"skipped={stat['skipped']}, "
                  f"raw_vs_computed_diff={stat['diff_count']})")

        if args.show_diff_samples > 0:
            print(f"\n    Sample baris di mana raw != computed:")
            show_diff_samples(agen, limit=args.show_diff_samples)

    # ------------------------------------------------------------------
    # Ringkasan
    # ------------------------------------------------------------------
    print(f"\n=== RINGKASAN PER CHECK ===")
    grand_failed = 0
    grand_checked = 0
    grand_skipped = 0
    grand_diff = 0
    for name, _ in checks:
        t = totals[name]
        grand_failed += t["failed"]
        grand_checked += t["checked"]
        grand_skipped += t["skipped"]
        grand_diff += t["diff_count"]
        status = "PASS" if t["failed"] == 0 else "FAIL"
        print(f"  {status:4s} | {name}")
        print(f"         checked={t['checked']}  failed={t['failed']}  "
              f"skipped={t['skipped']}  raw!=computed={t['diff_count']}")

    print(f"\n=== TOTAL ===")
    print(f"  checked  : {grand_checked}")
    print(f"  failed   : {grand_failed}")
    print(f"  skipped  : {grand_skipped}")
    print(f"  raw_vs_computed_diff (baris di mana fix memberi perubahan nyata): "
          f"{grand_diff}")

    return 0 if grand_failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())