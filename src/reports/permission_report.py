# /home/nitesane98/Documents/Sistadim-ERP/src/reports/permission_report.py
"""Laporan Permission — spec 11_laporan_permission.txt.

TEMPLATE LAYER ONLY. Data dari `PermissionReport` di src/services.

KONTRAK DATA (lihat docstring existing untuk detail lengkap):
    PermissionService.get_report(mode, filters) → dict
    mode = by_role | by_module | by_user | list_roles | list_modules |
           list_permissions | summary | full_access_roles | top_roles |
           by_action | users_by_role | multi_role_users | top_modules |
           matrix | by_status | inactive_roles | orphan_users |
           user_scopes | empty_roles | audit_user |
           export_excel | export_csv | send_recap | empty
"""
from __future__ import annotations

from typing import Any

from src.ui import SEPARATOR_LIGHT


_SEP = SEPARATOR_LIGHT

# Pembatas akhir tabel matriks (spec R8).
_SEP_MATRIX_END = "─" * 14

_ACTION_ORDER: tuple[str, ...] = ("C", "R", "U", "D", "V", "A")
_ACTION_LABELS: dict[str, str] = {
    "C": "Create",
    "R": "Read",
    "U": "Update",
    "D": "Delete",
    "V": "Void",
    "A": "Approve",
}


# ============================================================
# Helper internal — matrix cell builder
# ============================================================
def _matrix_cell(letter: str | None, inner_w: int, is_last: bool) -> str:
    """Satu cell matriks.

    - Non-last : f" {letter:^{inner_w-2}} "     (inner_w chars)
    - Last     : f" {letter:^{inner_w-2}} "[:-1] (inner_w-1 chars, trim)
    - None     : spasi penuh
    """
    if letter is None:
        raw = " " * inner_w
    else:
        raw = f" {letter:^{inner_w - 2}} "
    return raw[:-1] if is_last else raw


def _matrix_sep(module_col_w: int, role_col_w: int, n_roles: int) -> str:
    """Baris pemisah matriks: ─────┼─────┼ … ┼────."""
    parts = ["─" * module_col_w]
    for i in range(n_roles):
        parts.append("┼")
        parts.append("─" * (role_col_w - 1 if i == n_roles - 1 else role_col_w))
    return "".join(parts)


# ============================================================
# 6.1 / 6.4 — by_role
# ============================================================
def by_role(data: dict) -> dict[str, Any]:
    modules = data.get("modules") or []
    role_name = data.get("role_name") or "-"

    # Spec 6.5: role kosong → hanya pesan, tanpa header.
    if not modules:
        return empty({"role_name": role_name})

    lines = [
        "🔐 *LAPORAN PERMISSION*",
        f"👤 Role: {role_name}",
        "",
        f"📊 Total: {data.get('total_permission', 0)} permission",
    ]
    for mod in modules:
        lines.append("")
        lines.append(f"📋 {mod['module']}")
        for perm in mod["permissions"]:
            # Spec: "• create  · penjualan.create" → action:<8, lalu "· ".
            lines.append(f"• {perm['action']:<8}· {perm['code']}")
        lines.append(_SEP)
    return {"status": "SUCCESS", "message": "\n".join(lines).rstrip()}


# ============================================================
# 6.2 — by_module
# ============================================================
def by_module(data: dict) -> dict[str, Any]:
    lines = [
        "🔐 *LAPORAN PERMISSION*",
        f"📋 Module: {data.get('module') or '-'}",
        "",
        f"📊 Total: {data.get('total_permission', 0)} permission · "
        f"{data.get('total_role', 0)} role",
        "",
    ]
    for perm in data.get("permissions") or []:
        lines.append(f"• {perm['action']:<8}· {perm['code']}")
        lines.append(f"  Role: {', '.join(perm.get('roles') or [])}")
    lines.append(_SEP)
    return {"status": "SUCCESS", "message": "\n".join(lines)}


# ============================================================
# 6.3 — by_user
# ============================================================
def by_user(data: dict) -> dict[str, Any]:
    modules = data.get("modules") or []
    nama = data.get("nama") or "-"

    if not modules:
        return empty({"nama": nama})

    lines = [
        "🔐 *LAPORAN PERMISSION*",
        f"👤 User: {nama} ({data.get('user_id') or '-'})",
        f"🛡️ Role: {data.get('role_name') or '-'}",
        "",
        f"📊 Total: {data.get('total_permission', 0)} permission",
    ]
    for mod in modules:
        lines.append("")
        lines.append(f"📋 {mod['module']}")
        for perm in mod["permissions"]:
            lines.append(f"• {perm['action']}")
        lines.append(_SEP)
    return {"status": "SUCCESS", "message": "\n".join(lines).rstrip()}


# ============================================================
# 6.5 — empty
# ============================================================
def empty(data: dict | None = None) -> dict[str, Any]:
    data = data or {}
    if data.get("role_name"):
        msg = f"📭 Role {data['role_name']} belum memiliki permission aktif."
    elif data.get("nama"):
        msg = f"📭 User {data['nama']} tidak memiliki permission aktif."
    else:
        msg = "📭 Tidak ada data permission untuk filter yang diminta."
    return {"status": "SUCCESS", "message": msg}


# ============================================================
# 6.6 — list_roles
# ============================================================
def list_roles(data: dict) -> dict[str, Any]:
    items = data.get("items") or []
    lines = [
        "🔐 *DAFTAR ROLE*",
        f"📊 Total: {len(items)} role",
        _SEP,
    ]
    for i, item in enumerate(items, 1):
        lines.append(
            f"{i}. {item.get('role_code') or '-'} · "
            f"{item.get('permission_count', 0)} permission · "
            f"{item.get('status') or '-'}"
        )
    lines.append(_SEP)
    return {"status": "SUCCESS", "message": "\n".join(lines)}


# ============================================================
# 6.7 — list_modules
# ============================================================
def list_modules(data: dict) -> dict[str, Any]:
    items = data.get("items") or []
    lines = [
        "🔐 *DAFTAR MODULE*",
        f"📊 Total: {len(items)} module",
        _SEP,
    ]
    for i, item in enumerate(items, 1):
        lines.append(
            f"{i}. {item['module']} · {item.get('permission_count', 0)} permission"
        )
    lines.append(_SEP)
    return {"status": "SUCCESS", "message": "\n".join(lines)}


# ============================================================
# 6.8 — list_permissions
# ============================================================
def list_permissions(data: dict) -> dict[str, Any]:
    items = data.get("items") or []
    lines = [
        "🔐 *DAFTAR PERMISSION*",
        f"📊 Total: {data.get('total', len(items))} permission",
        _SEP,
    ]
    for i, item in enumerate(items, 1):
        lines.append(f"{i}. {item['code']} · {item.get('status') or '-'}")
    hidden = int(data.get("hidden") or 0)
    if hidden > 0:
        lines.append(f"… dan {hidden} permission lain.")
    lines.append(_SEP)
    return {"status": "SUCCESS", "message": "\n".join(lines)}


# ============================================================
# R1 — summary
# ============================================================
def summary(data: dict) -> dict[str, Any]:
    lines = [
        "🔐 *RINGKASAN PERMISSION*",
        f"📅 Snapshot: {data.get('snapshot') or '-'}",
        _SEP,
        f"👤 Total Role       : {data.get('total_role', 0)}",
        f"📋 Total Module     : {data.get('total_module', 0)}",
        f"🔑 Total Permission : {data.get('total_permission', 0)}",
        f"👥 Total User       : {data.get('total_user', 0)}",
        _SEP,
        f"✅ Role Aktif       : {data.get('role_aktif', 0)}",
        f"✅ Permission Aktif : {data.get('permission_aktif', 0)}",
        _SEP,
        "📊 Top 3 Role:",
    ]
    for i, item in enumerate(data.get("top_roles") or [], 1):
        lines.append(
            f"   {i}. *{item['role_code']}* · "
            f"{item.get('permission_count', 0)} permission"
        )
    lines.append(_SEP)
    return {"status": "SUCCESS", "message": "\n".join(lines)}


# ============================================================
# R2 — full_access_roles
# ============================================================
def full_access_roles(data: dict) -> dict[str, Any]:
    items = data.get("items") or []
    lines = [
        "🔐 *ROLE DENGAN FULL ACCESS*",
        f"📊 Total: {len(items)} role",
        _SEP,
    ]
    if not items:
        lines += ["", "📭 Tidak ada role dengan full access."]
        return {"status": "SUCCESS", "message": "\n".join(lines)}
    for item in items:
        lines += [
            f"📎 *{item['role_code']}*",
            "🔑 Full Access     : YA",
            f"📊 Total Permission: {item.get('permission_label', 'SEMUA')}",
            f"🛡️ Status          : {item.get('status') or '-'}",
            _SEP,
        ]
    lines += ["⚠️ Role ini memiliki akses penuh ke seluruh module.", _SEP]
    return {"status": "SUCCESS", "message": "\n".join(lines)}


# ============================================================
# R3 — top_roles
# ============================================================
def top_roles(data: dict) -> dict[str, Any]:
    items = data.get("items") or []
    lines = [
        "🔐 *TOP ROLE PERMISSION*",
        f"📅 Snapshot: {data.get('snapshot') or '-'}",
        _SEP,
    ]
    for i, item in enumerate(items, 1):
        lines.append(
            f"{i}. *{item['role_code']}* · "
            f"{item.get('permission_count', 0)} permission"
        )
    lines.append(_SEP)
    return {"status": "SUCCESS", "message": "\n".join(lines)}


# ============================================================
# R4 — by_action
# ============================================================
def by_action(data: dict) -> dict[str, Any]:
    lines = [
        "🔐 *PERMISSION ACTION*",
        f"📋 Module : {data.get('module') or '-'}",
        f"🔧 Action : {data.get('action') or '-'}",
        _SEP,
        f"🔑 Permission Code : {data.get('permission_code') or '-'}",
        "👥 Role yang punya :",
    ]
    roles = data.get("roles") or []
    for i, r in enumerate(roles, 1):
        lines.append(f"   {i}. {r}")
    lines += [_SEP, f"📊 Total Role: {len(roles)}", _SEP]
    return {"status": "SUCCESS", "message": "\n".join(lines)}


# ============================================================
# R5 — users_by_role
# ============================================================
def users_by_role(data: dict) -> dict[str, Any]:
    items = data.get("items") or []
    lines = [
        f"🔐 *USER DENGAN ROLE {data.get('role_code') or ''}*",
        f"📊 Total: {len(items)} user",
        _SEP,
    ]
    for i, item in enumerate(items, 1):
        lines.append(
            f"{i}. {item.get('nama') or '-'} ({item.get('user_id') or '-'}) · "
            f"{item.get('status') or '-'}"
        )
    lines.append(_SEP)
    return {"status": "SUCCESS", "message": "\n".join(lines)}


# ============================================================
# R6 — multi_role_users
# ============================================================
def multi_role_users(data: dict) -> dict[str, Any]:
    items = data.get("items") or []
    lines = [
        "🔐 *USER DENGAN MULTI-ROLE*",
        f"📊 Total: {len(items)} user",
        _SEP,
    ]
    for i, item in enumerate(items, 1):
        lines.append(
            f"{i}. *{item.get('nama') or '-'}* ({item.get('user_id') or '-'}) · "
            f"{len(item.get('roles') or [])} role"
        )
        for r in item.get("roles") or []:
            lines.append(f"   • {r}")
        lines.append(_SEP)
    return {"status": "SUCCESS", "message": "\n".join(lines).rstrip()}


# ============================================================
# R7 — top_modules
# ============================================================
def top_modules(data: dict) -> dict[str, Any]:
    items = data.get("items") or []
    lines = [
        "🔐 *TOP MODULE PERMISSION*",
        f"📅 Snapshot: {data.get('snapshot') or '-'}",
        _SEP,
    ]
    for i, item in enumerate(items, 1):
        lines.append(
            f"{i}. *{item['module']}* · {item.get('permission_count', 0)} permission · "
            f"{item.get('role_count', 0)} role"
        )
    lines.append(_SEP)
    return {"status": "SUCCESS", "message": "\n".join(lines)}


# ============================================================
# R8 — matrix
# ============================================================
def matrix(data: dict) -> dict[str, Any]:
    snapshot = data.get("snapshot") or "-"
    roles = data.get("roles") or []
    modules = data.get("modules") or []

    lines = [
        "🔐 *MATRIKS PERMISSION*",
        f"📅 Snapshot: {snapshot}",
        _SEP,
    ]

    if not roles or not modules:
        lines += ["", "📭 Tidak ada data matriks permission."]
        return {"status": "SUCCESS", "message": "\n".join(lines)}

    module_col_w = max(15, max(len(m["module"]) for m in modules) + 3)
    role_col_w = max(5, max(len(r["abbr"]) for r in roles) + 2)

    # Header
    header = f"{'Module':<{module_col_w}}"
    for i, r in enumerate(roles):
        header += "|" + _matrix_cell(r["abbr"], role_col_w, i == len(roles) - 1)
    lines.append(header)
    lines.append(_matrix_sep(module_col_w, role_col_w, len(roles)))

    # Body per module
    seen_actions: set[str] = set()
    for idx, mod in enumerate(modules):
        role_actions = mod.get("role_actions") or {}
        per_role = [role_actions.get(r["role_code"], []) for r in roles]
        max_rows = max((len(a) for a in per_role), default=0) or 1

        for row_i in range(max_rows):
            prefix = (
                f"{mod['module']:<{module_col_w}}"
                if row_i == 0
                else " " * module_col_w
            )
            for j, acts in enumerate(per_role):
                is_last = j == len(roles) - 1
                if not acts:
                    letter: str | None = "-" if row_i == 0 else None
                elif row_i < len(acts):
                    letter = str(acts[row_i]).upper()[:1]
                    seen_actions.add(letter)
                else:
                    letter = None
                prefix += "|" + _matrix_cell(letter, role_col_w, is_last)
            lines.append(prefix)

        if idx < len(modules) - 1:
            lines.append(_matrix_sep(module_col_w, role_col_w, len(roles)))

    lines.append(_SEP_MATRIX_END)
    lines.append("")
    lines.append("📌 Keterangan:")

    active = [a for a in _ACTION_ORDER if a in seen_actions]
    for i in range(0, len(active), 3):
        chunk = active[i : i + 3]
        lines.append(" · ".join(f"{a} = {_ACTION_LABELS[a]}" for a in chunk))
    lines.append(_SEP)

    return {"status": "SUCCESS", "message": "\n".join(lines).rstrip()}


# ============================================================
# R9 — by_status
# ============================================================
def by_status(data: dict) -> dict[str, Any]:
    status = str(data.get("status") or "").upper()
    items = data.get("items") or []
    lines = [
        f"🔐 *PERMISSION {status}*",
        f"📊 Total: {len(items)} permission",
        _SEP,
    ]
    for i, item in enumerate(items, 1):
        lines.append(f"{i}. {item['module']}.{item['action']} · {item['code']}")
    if status == "NONAKTIF":
        lines += [
            _SEP,
            "ℹ️ Permission di atas tidak dapat dipakai oleh role manapun.",
        ]
    lines.append(_SEP)
    return {"status": "SUCCESS", "message": "\n".join(lines)}


# ============================================================
# R10 — inactive_roles
# ============================================================
def inactive_roles(data: dict) -> dict[str, Any]:
    items = data.get("items") or []
    lines = [
        "🔐 *ROLE NONAKTIF*",
        f"📊 Total: {len(items)} role",
        _SEP,
    ]
    for item in items:
        lines += [
            f"📎 *{item['role_code']}*",
            f"🆔 Role ID    : {item.get('role_id') or '-'}",
            f"🔑 Permission : {item.get('permission_count', 0)}",
            "📊 Status     : NONAKTIF",
            _SEP,
        ]
    return {"status": "SUCCESS", "message": "\n".join(lines)}


# ============================================================
# R11 — orphan_users
# ============================================================
def orphan_users(data: dict) -> dict[str, Any]:
    items = data.get("items") or []
    lines = [
        "🔐 *USER TANPA ROLE*",
        f"📊 Total: {len(items)} user",
        _SEP,
    ]
    for i, item in enumerate(items, 1):
        lines.append(
            f"{i}. *{item.get('nama') or '-'}* ({item.get('user_id') or '-'}) · "
            f"{item.get('status') or '-'}"
        )
    lines += [_SEP, "ℹ️ Segera assign role untuk user di atas.", _SEP]
    return {"status": "SUCCESS", "message": "\n".join(lines)}


# ============================================================
# R12 — user_scopes
# ============================================================
def user_scopes(data: dict) -> dict[str, Any]:
    lines = [
        "🔐 *USER SCOPE*",
        f"👤 User: {data.get('nama') or '-'} ({data.get('user_id') or '-'})",
        f"🛡️ Role: {data.get('role_name') or '-'}",
        _SEP,
    ]
    items = data.get("items") or []
    lines.append(f"📊 Total Scope: {len(items)}")
    lines.append(_SEP)
    for i, item in enumerate(items, 1):
        lines += [
            f"{i}. *{item.get('scope_type') or '-'}*",
            f"   Key   : {item.get('scope_key') or '-'}",
            f"   Value : {item.get('scope_value') or '-'}",
            f"   Status: {item.get('status') or '-'}",
            _SEP,
        ]
    return {"status": "SUCCESS", "message": "\n".join(lines)}


# ============================================================
# R13 — empty_roles
# ============================================================
def empty_roles(data: dict) -> dict[str, Any]:
    items = data.get("items") or []
    lines = [
        "🔐 *ROLE TANPA PERMISSION*",
        f"📊 Total: {len(items)} role",
        _SEP,
    ]
    for i, item in enumerate(items, 1):
        lines.append(f"{i}. *{item.get('role_code') or '-'}*")
    lines += [_SEP, "ℹ️ Role di atas belum memiliki permission aktif.", _SEP]
    return {"status": "SUCCESS", "message": "\n".join(lines)}


# ============================================================
# R14 — audit_user
# ============================================================
def audit_user(data: dict) -> dict[str, Any]:
    lines = [
        "🔐 *AUDIT PERMISSION USER*",
        f"👤 User: {data.get('nama') or '-'} ({data.get('user_id') or '-'})",
        f"📅 Periode: {data.get('periode') or '-'}",
        _SEP,
    ]
    items = data.get("items") or []
    if not items:
        lines += ["", "📭 Tidak ada riwayat perubahan permission."]
        return {"status": "SUCCESS", "message": "\n".join(lines)}
    lines.append("📝 Riwayat Perubahan:")
    for i, item in enumerate(items, 1):
        lines.append(f"   {i}. {item['date']} · {item['description']}")
    lines.append(_SEP)
    return {"status": "SUCCESS", "message": "\n".join(lines)}


# ============================================================
# R15 — export_excel / export_csv
# ============================================================
def _export_render(data: dict, label: str) -> dict[str, Any]:
    lines = [
        f"📥 *DOWNLOAD {label} PERMISSION*",
        f"📅 Periode : {data.get('periode') or 'Semua'}",
        f"🧾 Jumlah  : {data.get('count', 0)} permission",
        _SEP,
        f"🔗 Link    : {data.get('url') or '-'}",
        _SEP,
    ]
    columns = data.get("columns") or []
    if columns:
        lines.append(f"ℹ️ Kolom: {', '.join(columns)}")
    return {"status": "SUCCESS", "message": "\n".join(lines)}


def export_excel(data: dict) -> dict[str, Any]:
    return _export_render(data, "EXCEL")


def export_csv(data: dict) -> dict[str, Any]:
    return _export_render(data, "CSV")


# ============================================================
# R16 — send_recap
# ============================================================
def send_recap(data: dict) -> dict[str, Any]:
    if not data.get("has_data", True):
        lines = [
            "🔐 *REKAP PERMISSION*",
            f"📅 {data.get('snapshot') or '-'}",
            _SEP,
            "📭 Tidak ada data permission untuk dikirim.",
            _SEP,
        ]
        return {"status": "SUCCESS", "message": "\n".join(lines)}

    nama = data.get("recipient_nama")
    nomor = data.get("recipient_nomor")
    if nama and nomor:
        sent_to = f"{nama} ({nomor})"
    elif nama or nomor:
        sent_to = nama or nomor
    else:
        sent_to = "-"
    return {
        "status": "SUCCESS",
        "message": f"✅ Rekap permission dikirim ke {sent_to}.",
    }


__all__ = [
    "by_role", "by_module", "by_user", "empty",
    "list_roles", "list_modules", "list_permissions",
    "summary", "full_access_roles", "top_roles",
    "by_action", "users_by_role", "multi_role_users",
    "top_modules", "matrix", "by_status", "inactive_roles",
    "orphan_users", "user_scopes", "empty_roles",
    "audit_user", "export_excel", "export_csv", "send_recap",
]