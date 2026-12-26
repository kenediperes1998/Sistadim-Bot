#!/usr/bin/env python3
"""scripts/verify_boundary_row_and_batch.py

Verifikasi terpadu setelah fix `_is_boundary_row`:

  1. `_is_boundary_row` ADA dan berfungsi (tidak NameError).
  2. `derive_termin_hari` dapat dijalankan tanpa crash.
  3. `derive_agen` untuk agen TANPA termin tersimpan (kasus Otista) tidak
     crash.

Jalankan:
    python -m scripts.verify_boundary_row_and_batch
"""
from __future__ import annotations

import sys
from datetime import date, timedelta
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

# ============================================================
# Test 1 — _is_boundary_row tersedia & fungsi
# ============================================================
def test_boundary_row_defined():
    from src.services import derivasi
    assert hasattr(derivasi, "_is_boundary_row"), (
        "FAIL: `_is_boundary_row` tidak ada di src/services/derivasi.py"
    )
    fn = derivasi._is_boundary_row
    assert callable(fn), "FAIL: `_is_boundary_row` bukan callable"

    # Marker TERBITKAN INVOICE → True
    assert fn(None, "TERBITKAN INVOICE") is True
    assert fn(None, "terbitkan invoice") is True

    # total_invoice terisi → True
    assert fn("8000000", None) is True
    assert fn("1", None) is True

    # Keduanya kosong / "0" → False
    assert fn(None, None) is False
    assert fn("0", None) is False
    assert fn("", "") is False

    print("[OK  ] Test 1: `_is_boundary_row` tersedia & semantik sesuai")


# ============================================================
# Test 2 — derive_termin_hari tidak crash
# ============================================================
def test_derive_termin_hari_no_crash():
    from src.services.derivasi import derive_termin_hari
    base = date(2026, 1, 1)
    rows = []
    for i in range(14):
        rows.append({
            "master_id": i + 1,
            "tanggal": (base + timedelta(days=i)).isoformat(),
            "nama_customer": "CUST",
            "total_invoice": "1000000" if (i + 1) % 7 == 0 else None,
            "status_invoice": None,
            "jatuh_tempo": None,
        })
    try:
        hari = derive_termin_hari(rows)
    except NameError as exc:
        print(f"[FAIL] Test 2: derive_termin_hari crash NameError: {exc}")
        raise
    assert isinstance(hari, int) and hari > 0, (
        f"FAIL: hari={hari} bukan int positif"
    )
    print(f"[OK  ] Test 2: derive_termin_hari tidak crash (hari={hari})")


# ============================================================
# Test 3 — derive_agen untuk agen baru (simulasi Otista)
# ============================================================
def test_derive_agen_new_agen_no_crash():
    """Simulasi: agen dengan staging data tapi BELUM ada di transaksi.agen.

    Wajib melalui DB live. Skip jika tidak ada koneksi.
    """
    try:
        from sqlalchemy import text
        from src.database.connection import pg_engine
        with pg_engine.connect() as conn:
            conn.execute(text("SELECT 1")).fetchone()
    except Exception as exc:
        print(f"[SKIP] Test 3: butuh koneksi DB live ({type(exc).__name__})")
        return

    from src.services.derive_worker import DeriveWorker
    from sqlalchemy import text as _text

    # Cari agen yang ada di staging_master tapi TIDAK ada di transaksi.agen
    with pg_engine.connect() as conn:
        rows = conn.execute(_text("""
            SELECT DISTINCT sm.nama_agen
              FROM transaksi.staging_master sm
              LEFT JOIN transaksi.agen a ON a.nama_agen = sm.nama_agen
             WHERE sm.nama_agen IS NOT NULL AND sm.nama_agen <> ''
               AND a.agen_id IS NULL
             LIMIT 1
        """)).fetchall()

    if not rows:
        print("[SKIP] Test 3: tidak ada agen baru di staging_master "
              "yang belum ada di transaksi.agen (sudah semua di-derive)")
        return

    agen = rows[0][0]
    worker = DeriveWorker(pg_engine)
    try:
        r = worker.derive_agen(agen, force=True)
    except NameError as exc:
        print(f"[FAIL] Test 3: derive_agen('{agen}') crash NameError: {exc}")
        raise
    assert r.get("status") == "FRESH", (
        f"FAIL: agen baru '{agen}' status={r.get('status')}"
    )
    print(f"[OK  ] Test 3: derive_agen('{agen}') status=FRESH "
          f"batches={r.get('batches')}")


# ============================================================
# Main
# ============================================================
def main() -> int:
    print("=== verify_boundary_row_and_batch ===\n")
    try:
        test_boundary_row_defined()
        test_derive_termin_hari_no_crash()
        test_derive_agen_new_agen_no_crash()
    except AssertionError as exc:
        print(str(exc))
        return 1
    print("\nHASIL: LULUS.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())