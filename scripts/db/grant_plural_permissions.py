#!/usr/bin/env python3
"""Opsi A — Duplikasi grant ke role existing untuk permission plural baru.

Konteks:
    `scripts/db/seed_missing_permissions.py` menambahkan 31 permission baru
    ke `security.permission` (customers.*, user_scopes.*, requests.*,
    outputs.*, categories.*, units.*, roles.delete, permissions.delete,
    audit_log.create). Tabel `security.role_permission` BELUM memuat grant
    untuk permission-permission baru tersebut, sehingga role non-full-access
    (mis. ROLE004) masih ditolak saat mengakses route plural (`/customers/`).

Strategi Opsi A:
    Untuk setiap pasangan (singular, plural) di mana role R sudah memiliki
    singular, tambahkan plural ke role R juga. Grant bersifat idempotent
    (`WHERE NOT EXISTS`), aman dijalankan berulang.

    Permission tanpa padanan singular existing (categories.*, units.*,
    audit_log.create) di-grant ke role full_access (ROLE001, ROLE005).

[FIX-AMBIGUOUS-PARAM]
    Bind parameter dipisah: `:role_id` (target) vs `:role_check`
    (perbandingan), `:perm_id` (target) vs `:perm_check` (perbandingan).
    Mencegah psycopg3 menyimpulkan tipe berbeda untuk satu parameter
    — masalah yang sama pernah terjadi di `seed_missing_permissions.py`.

Pemakaian:
    python -m scripts.db.grant_plural_permissions                    # dry-run
    python -m scripts.db.grant_plural_permissions --commit           # tulis
    python -m scripts.db.grant_plural_permissions --role ROLE004     # filter
    python -m scripts.db.grant_plural_permissions --role ROLE004 --commit
"""
from __future__ import annotations

import argparse
import logging
import re
import sys
from collections import defaultdict
from pathlib import Path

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
log = logging.getLogger("grant_plural_permissions")


# (existing_singular_code, new_plural_code, mapping_note)
SINGULAR_TO_PLURAL: list[tuple[str, str, str]] = [
    ("customer.create",    "customers.create",    "direct"),
    ("customer.read",      "customers.read",      "direct"),
    ("customer.update",    "customers.update",    "direct"),
    ("customer.disable",   "customers.delete",    "disable = soft-delete"),
    ("user_scope.create",  "user_scopes.create",  "direct"),
    ("user_scope.read",    "user_scopes.read",    "direct"),
    ("user_scope.update",  "user_scopes.update",  "direct"),
    ("user_scope.disable", "user_scopes.delete",  "disable = soft-delete"),
    ("request.create",     "requests.create",     "direct"),
    ("request.read",       "requests.read",       "direct"),
    ("request.update",     "requests.update",     "direct"),
    ("request.cancel",     "requests.delete",     "cancel ~ CRUD delete"),
    ("output.create",      "outputs.create",      "direct"),
    ("output.read",        "outputs.read",        "direct"),
    ("output.update",      "outputs.update",      "direct"),
    ("output.manage",      "outputs.delete",      "manage includes delete"),
    ("roles.disable",      "roles.delete",        "disable = soft-delete"),
    ("permissions.disable","permissions.delete",  "disable = soft-delete"),
]


# Permission tanpa padanan singular. Grant ke role full_access saja.
NEW_MODULE_GRANTS: list[str] = [
    "categories.create", "categories.read", "categories.update", "categories.delete",
    "units.create", "units.read", "units.update", "units.delete",
    "audit_log.create",
]


def _detect_id_generator(existing_ids: list[str],
                         default_prefix: str = "RP",
                         default_width: int = 4):
    prefix = default_prefix
    width = default_width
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
            "Format role_permission_id tidak terdeteksi. "
            "Fallback %s + %d digit.", prefix, width,
        )
    counter = [max_num]

    def _next() -> str:
        counter[0] += 1
        return f"{prefix}{counter[0]:0{width}d}"

    return _next


def seed(*, dry_run: bool, role_filter: list[str] | None = None) -> int:
    # ---- Phase 1: baca state ----
    with pg_engine.connect() as conn:
        rows = conn.execute(text("""
            SELECT permission_id, permission_code
              FROM security.permission
        """)).fetchall()
        permissions_by_code = {
            str(r.permission_code).strip(): str(r.permission_id).strip()
            for r in rows
            if r.permission_code
        }
        code_by_permission_id = {v: k for k, v in permissions_by_code.items()}

        rows = conn.execute(text("""
            SELECT role_id, permission_id
              FROM security.role_permission
             WHERE status IN ('AKTIF','ACTIVE')
        """)).fetchall()
        existing_grants: set[tuple[str, str]] = {
            (str(r.role_id).strip(), str(r.permission_id).strip())
            for r in rows
        }

        role_has_permission: dict[str, set[str]] = defaultdict(set)
        for role_id, pid in existing_grants:
            code = code_by_permission_id.get(pid)
            if code:
                role_has_permission[role_id].add(code)

        rows = conn.execute(text("""
            SELECT role_id
              FROM security.role
             WHERE full_access IS TRUE
               AND status IN ('AKTIF','ACTIVE')
             ORDER BY role_id
        """)).fetchall()
        full_access_roles = {str(r.role_id).strip() for r in rows}

        rp_ids = [
            str(r[0])
            for r in conn.execute(
                text("SELECT role_permission_id FROM security.role_permission")
            ).fetchall()
        ]

    log.info("Role full_access               : %s", sorted(full_access_roles))
    log.info("Permission di DB               : %d", len(permissions_by_code))
    log.info("Grant existing (role, perm)    : %d", len(existing_grants))

    # ---- Phase 2: susun additions ----
    additions: list[dict] = []
    seen_pairs: set[tuple[str, str]] = set()

    def _add(role_id: str, code: str, reason: str) -> None:
        if role_filter and role_id not in role_filter:
            return
        pid = permissions_by_code.get(code)
        if pid is None:
            log.warning("  skip %s ← %s: permission_code tidak ada di DB.",
                        role_id, code)
            return
        key = (role_id, pid)
        if key in existing_grants or key in seen_pairs:
            return
        seen_pairs.add(key)
        additions.append({
            "role_id": role_id,
            "permission_id": pid,
            "permission_code": code,
            "reason": reason,
        })

    # 2a. Mirror singular → plural
    for singular, plural, note in SINGULAR_TO_PLURAL:
        for role_id, codes in role_has_permission.items():
            if singular in codes:
                _add(role_id, plural, f"mirror {singular} ({note})")

    # 2b. Full access roles → NEW_MODULE_GRANTS
    for role_id in full_access_roles:
        for code in NEW_MODULE_GRANTS:
            _add(role_id, code, "full-access role")

    log.info("Kandidat grant baru            : %d", len(additions))

    by_role: dict[str, list[dict]] = defaultdict(list)
    for a in additions:
        by_role[a["role_id"]].append(a)
    for role_id in sorted(by_role):
        log.info("  %s:", role_id)
        for a in sorted(by_role[role_id], key=lambda x: x["permission_code"]):
            log.info("    + %-26s ← %s", a["permission_code"], a["reason"])

    if not additions:
        log.info("Tidak ada grant baru — role_permission sudah konsisten.")
        return 0

    if dry_run:
        log.info("DRY-RUN — gunakan --commit untuk menulis DB.")
        return 0

    # ---- Phase 3: insert (per-row transaction, atomik per baris) ----
    next_id = _detect_id_generator(rp_ids)
    written = 0
    failures = 0
    for a in additions:
        rid = next_id()
        try:
            with pg_engine.begin() as conn:
                result = conn.execute(
                    text("""
                        INSERT INTO security.role_permission
                            (role_permission_id, role_id, permission_id,
                             status, created_at)
                        SELECT :rid, :role_id, :perm_id,
                               'AKTIF', now()
                         WHERE NOT EXISTS (
                             SELECT 1 FROM security.role_permission
                              WHERE role_id = :role_check
                                AND permission_id = :perm_check
                         )
                    """),
                    {
                        "rid":        rid,
                        "role_id":    a["role_id"],
                        "perm_id":    a["permission_id"],
                        "role_check": a["role_id"],
                        "perm_check": a["permission_id"],
                    },
                )
                inserted = int(result.rowcount or 0)
                written += inserted
                if inserted == 0:
                    log.info("  skip (sudah ada): %s ← %s",
                             a["role_id"], a["permission_code"])
        except Exception as exc:
            failures += 1
            log.warning("  FAIL %s ← %s: %s",
                        a["role_id"], a["permission_code"], exc)

    log.info("SELESAI — %d baris ditulis, %d kegagalan.", written, failures)

    # ---- Phase 4: verifikasi ----
    with pg_engine.connect() as conn:
        rows = conn.execute(text("""
            SELECT rp.role_id, p.permission_code
              FROM security.role_permission rp
              JOIN security.permission p ON p.permission_id = rp.permission_id
             WHERE rp.status IN ('AKTIF','ACTIVE')
        """)).fetchall()
        final_grants = {(str(r.role_id), str(r.permission_code)) for r in rows}

    expected = {(a["role_id"], a["permission_code"]) for a in additions}
    missing = expected - final_grants
    if missing:
        log.error("VERIFY FAIL — %d grant tidak ada di DB:", len(missing))
        for role_id, code in sorted(missing):
            log.error("  - %s ← %s", role_id, code)
        return 1
    log.info("VERIFY OK — semua %d grant terkonfirmasi di DB.", len(expected))
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--commit", action="store_true",
                   help="Tulis ke DB (default: dry-run).")
    p.add_argument("--role", action="append", default=None,
                   help="Batasi ke role_id tertentu (dapat diulang).")
    args = p.parse_args(argv)
    return seed(dry_run=not args.commit, role_filter=args.role)


if __name__ == "__main__":
    raise SystemExit(main())