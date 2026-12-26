#!/usr/bin/env python3
"""Tambahkan 31 permission yang direferensikan codebase tetapi belum ada
di tabel `security.permission`.

Aturan:
  * Idempotent — menggunakan `INSERT ... WHERE NOT EXISTS` pada
    `permission_code`, sehingga aman dijalankan berulang.
  * Tidak mengubah / menghapus baris yang sudah ada.
  * Tidak menyentuh `security.role_permission` (role assignment
    dilakukan pada langkah terpisah).
  * Format `permission_id` dideteksi dari baris existing
    (pola `<ALPHA><DIGITS>`); fallback ke `PERM` + 4 digit.

[FIX-SEED-AMBIGUOUS-PARAM]
  Sebelumnya `:code` dipakai di dua posisi query INSERT — sebagai
  nilai target kolom `permission_code VARCHAR(100)` dan sebagai
  nilai perbandingan `WHERE permission_code = :code`. psycopg3
  menolak satu parameter yang diinferensi sebagai dua tipe berbeda
  (`text` vs `character varying`) dan melempar:

      psycopg.errors.AmbiguousParameter:
      inconsistent types deduced for parameter $4

  Perbaikan: pisahkan menjadi dua bind berbeda (`:code_insert` dan
  `:code_check`) dengan nilai identik. Tidak ada perubahan semantik.

Pemakaian:
    python -m scripts.db.seed_missing_permissions           # dry-run
    python -m scripts.db.seed_missing_permissions --commit  # tulis DB
"""
from __future__ import annotations

import argparse
import logging
import re
import sys
from pathlib import Path
from typing import Callable

_HERE = Path(__file__).resolve()
_ROOT = _HERE
while _ROOT.parent != _ROOT and not (_ROOT / "src").is_dir():
    _ROOT = _ROOT.parent
sys.path.insert(0, str(_ROOT))

from sqlalchemy import text
from src.database.connection import pg_engine

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
log = logging.getLogger("seed_missing_permissions")


# (module, action, permission_code, description)
#
# Sumber pemakaian lengkap ada di docstring atas dan ringkasan respons.
# Baris-baris ini TIDAK akan bentrok dengan yang sudah ada di DB,
# karena semua permission_code di bawah belum ada (diverifikasi
# lewat `Testing/verify_request01.py`).
MISSING_PERMISSIONS: list[tuple[str, str, str, str]] = [
    # routes/audit.py
    ("audit_log", "create", "audit_log.create", "Buat entri audit log manual"),

    # routes/categories.py + middleware._permission_for
    ("categories", "create", "categories.create", "Tambah kategori master"),
    ("categories", "read",   "categories.read",   "Lihat kategori master"),
    ("categories", "update", "categories.update", "Ubah kategori master"),
    ("categories", "delete", "categories.delete", "Hapus kategori master"),

    # routes/units.py + middleware._permission_for
    ("units", "create", "units.create", "Tambah satuan master"),
    ("units", "read",   "units.read",   "Lihat satuan master"),
    ("units", "update", "units.update", "Ubah satuan master"),
    ("units", "delete", "units.delete", "Hapus satuan master"),

    # routes/customers.py  (plural, berbeda dari customer.* di CRUD)
    ("customers", "create", "customers.create", "Tambah customer (route /customers)"),
    ("customers", "read",   "customers.read",   "Lihat customer (route /customers)"),
    ("customers", "update", "customers.update", "Ubah customer (route /customers)"),
    ("customers", "delete", "customers.delete", "Hapus customer (route /customers)"),

    # WhatsAppCrud.PERMISSION_MODULE_MAP['user_role'] → 'user_roles'
    ("user_roles", "create", "user_roles.create", "Assign user-role"),
    ("user_roles", "read",   "user_roles.read",   "Lihat user-role"),
    ("user_roles", "update", "user_roles.update", "Ubah user-role"),
    ("user_roles", "delete", "user_roles.delete", "Hapus user-role"),

    # WhatsAppCrud.PERMISSION_MODULE_MAP['user_scope'] → 'user_scopes'
    ("user_scopes", "create", "user_scopes.create", "Tambah user_scope"),
    ("user_scopes", "read",   "user_scopes.read",   "Lihat user_scope"),
    ("user_scopes", "update", "user_scopes.update", "Ubah user_scope"),
    ("user_scopes", "delete", "user_scopes.delete", "Hapus user_scope"),

    # WhatsAppCrud.PERMISSION_MODULE_MAP['request'] → 'requests'
    ("requests", "create", "requests.create", "Buat request"),
    ("requests", "read",   "requests.read",   "Lihat request"),
    ("requests", "update", "requests.update", "Ubah request"),
    ("requests", "delete", "requests.delete", "Hapus request"),

    # WhatsAppCrud.PERMISSION_MODULE_MAP['output'] → 'outputs'
    ("outputs", "create", "outputs.create", "Buat output"),
    ("outputs", "read",   "outputs.read",   "Lihat output"),
    ("outputs", "update", "outputs.update", "Ubah output"),
    ("outputs", "delete", "outputs.delete", "Hapus output"),

    # WhatsAppCrud.DELETE_PERMISSION_ACTION (role/permission = 'delete')
    ("roles", "delete", "roles.delete", "Hapus role master"),
    ("permissions", "delete", "permissions.delete", "Hapus permission master"),
]


def _detect_id_generator(existing_ids: list[str]) -> Callable[[], str]:
    """Deteksi format permission_id dari baris existing.

    Mendukung pola `<ALPHA><DIGITS>` (mis. `PERM0001`, `PERM-001`,
    `PRM001`). Jika tidak ada baris cocok → fallback `PERM` + 4 digit
    dan dilaporkan lewat WARNING.
    """
    prefix = "PERM"
    width = 4
    max_num = 0
    seen = False
    for raw in existing_ids:
        m = re.match(r"^([A-Za-z_]+)(\d+)$", str(raw or "").strip())
        if not m:
            continue
        seen = True
        prefix = m.group(1)
        digits = m.group(2)
        width = max(width, len(digits))
        try:
            n = int(digits)
        except ValueError:
            continue
        if n > max_num:
            max_num = n
    if not seen:
        log.warning(
            "Format permission_id tidak terdeteksi (PERMxxxx). "
            "Fallback ke prefix=%r width=%d.",
            prefix, width,
        )
    counter = [max_num]

    def _next() -> str:
        counter[0] += 1
        return f"{prefix}{counter[0]:0{width}d}"

    return _next


def seed(*, dry_run: bool) -> int:
    # ---- Phase 1: baca state existing (read-only) ----
    with pg_engine.connect() as conn:
        existing_ids = [
            str(r[0])
            for r in conn.execute(
                text("SELECT permission_id FROM security.permission "
                     "ORDER BY permission_id")
            ).fetchall()
        ]
        existing_codes = {
            str(r[0]).strip()
            for r in conn.execute(
                text("SELECT permission_code FROM security.permission")
            ).fetchall()
            if r[0]
        }

    missing = [
        row for row in MISSING_PERMISSIONS if row[2] not in existing_codes
    ]

    log.info("Permission existing  : %d", len(existing_codes))
    log.info("Kandidat tambahan    : %d", len(missing))

    if not missing:
        log.info("Tidak ada yang perlu ditambahkan — sudah lengkap.")
        return 0

    for module, action, code, _ in missing:
        log.info("  + %-28s (module=%-14s action=%s)", code, module, action)

    if dry_run:
        log.info("DRY-RUN — gunakan --commit untuk menulis DB.")
        return 0

    # ---- Phase 2: tulis (idempotent) ----
    #
    # [FIX-SEED-AMBIGUOUS-PARAM]
    # `:code` sebelumnya dipakai sebagai nilai target VARCHAR(100)
    # sekaligus nilai perbandingan `WHERE permission_code = :code`.
    # psycopg3 menyimpulkan dua tipe berbeda (text vs varchar) dan
    # melempar AmbiguousParameter. Pemisahan `:code_insert` +
    # `:code_check` (nilai identik) menghilangkan ambiguitas.
    #
    # `WHERE NOT EXISTS` menjaga idempotensi meski skrip dijalankan
    # ulang atau paralel (tidak ada UNIQUE constraint pada
    # permission_code di DDL 002_security_tables.sql).
    next_id = _detect_id_generator(existing_ids)
    written = 0
    with pg_engine.begin() as conn:
        for module, action, code, desc in missing:
            pid = next_id()
            result = conn.execute(
                text("""
                    INSERT INTO security.permission
                        (permission_id, module, action,
                         permission_code, description, status)
                    SELECT :pid, :module, :action,
                           :code_insert, :desc, 'AKTIF'
                     WHERE NOT EXISTS (
                         SELECT 1 FROM security.permission
                          WHERE permission_code = :code_check
                     )
                """),
                {
                    "pid":         pid,
                    "module":      module,
                    "action":      action,
                    "code_insert": code,
                    "code_check":  code,
                    "desc":        desc,
                },
            )
            written += int(result.rowcount or 0)

    log.info("SELESAI — %d baris ditulis ke security.permission.", written)
    if written != len(missing):
        log.warning(
            "Sebagian baris tidak tertulis karena sudah ada "
            "(race / dijalankan paralel)."
        )
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--commit", action="store_true",
                   help="Tulis ke DB (default: dry-run).")
    args = p.parse_args(argv)
    return seed(dry_run=not args.commit)


if __name__ == "__main__":
    raise SystemExit(main())