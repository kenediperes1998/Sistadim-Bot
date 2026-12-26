# /home/nitesane98/Documents/Sistadim-ERP/api/dependencies/scope.py
"""[FIX-ROLE-FULL-ACCESS] Bypass scope untuk user dengan role `full_access`.

Perubahan pada iterasi ini:
  - `_user_scope_required()` menambahkan log DEBUG ketika bypass
    aktif untuk memudahkan review ("scope_required=TRUE tapi role
    full_access → bypass"). Logging ini additive; tidak mengubah
    return value.
  - `_TRUE_FLAGS` disamakan dengan `authorization._ACTIVE_FLAGS`
    agar flag `"Y"` (dipakai user_service & rbac) konsisten.

`Authorization.has_full_access_role()` di src/auth/authorization.py
diperbarui untuk memeriksa role_id/role_code/role_name, sehingga
ROLE001 & ROLE005 selalu diperlakukan sebagai full access.
"""
from __future__ import annotations

import logging
import re
from typing import Any, Iterable

from fastapi import HTTPException

from src.auth.runtime import authorization
from src.auth.session import Session


logger = logging.getLogger(__name__)

_SCOPE_TYPE = "SHEET"

_SCOPE_KEY_B: tuple[str, ...] = ("B_SHEET", "B", "SPREADSHEET_B")
_SCOPE_KEY_C: tuple[str, ...] = ("C_SHEET", "C", "SPREADSHEET_C")

_ACTIVE_FLAGS = {"AKTIF", "ACTIVE", "1", "TRUE", "YA", "YES", "Y"}
# [FIX-ROLE-FULL-ACCESS] Disamakan dengan authorization._ACTIVE_FLAGS.
_TRUE_FLAGS = {"1", "TRUE", "YES", "YA", "Y", "AKTIF", "ACTIVE"}


def _is_active(value: Any) -> bool:
    return str(value or "").strip().upper() in _ACTIVE_FLAGS


def _user_scope_required(user_id: str) -> bool:
    """[FIX-ROLE-FULL-ACCESS] True hanya bila user ditandai `scope_required`
    DAN tidak memiliki role `full_access`.

    ROLE001 (OWNER) dan ROLE005 (Developer IT) memakai role dengan
    `full_access=TRUE` (atau identifier privileged); mereka tidak boleh
    dibatasi scope meski kolom `dB_users.scope_required` bernilai TRUE.
    """
    if not str(user_id or "").strip():
        return False
    try:
        user = authorization._user(user_id)
    except Exception:  # noqa: BLE001
        return False
    if not user:
        return False

    # [FIX-ROLE-FULL-ACCESS] Bypass scope untuk role full_access.
    try:
        if authorization.has_full_access_role(user_id):
            logger.debug(
                "SCOPE-BYPASS user=%s: role full_access aktif; "
                "scope_required diabaikan.", user_id,
            )
            return False
    except Exception:  # noqa: BLE001
        logger.warning(
            "has_full_access_role gagal untuk %s", user_id, exc_info=True,
        )

    return str(user.get("scope_required") or "").strip().upper() in _TRUE_FLAGS


def _collect_scoped_values(user_id: str, scope_keys: tuple[str, ...]) -> set[str]:
    values: set[str] = set()
    scopes_repo = getattr(authorization, "scopes", None)
    if scopes_repo is None:
        return values
    for key in scope_keys:
        try:
            rows = scopes_repo.find({
                "user_id": user_id,
                "scope_type": _SCOPE_TYPE,
                "scope_key": key,
            })
        except Exception:  # noqa: BLE001
            continue
        for row in rows or []:
            if not _is_active(row.get("status")):
                continue
            value = str(row.get("scope_value") or "").strip()
            if value:
                values.add(value)
    return values


def _scoped_values(user_id: str, scope_keys: tuple[str, ...]) -> set[str] | None:
    if not _user_scope_required(user_id):
        return None
    return _collect_scoped_values(user_id, scope_keys)


def scoped_b_sheets(session: Session) -> set[str] | None:
    return _scoped_values(session.user_id, _SCOPE_KEY_B)


def scoped_c_sheets(session: Session) -> set[str] | None:
    return _scoped_values(session.user_id, _SCOPE_KEY_C)


def filter_b(session: Session, sheets: Iterable[str]) -> list[str]:
    allowed = scoped_b_sheets(session)
    items = [str(s).strip() for s in (sheets or []) if str(s).strip()]
    if allowed is None:
        return items
    return [s for s in items if s in allowed]


def filter_c(session: Session, sheets: Iterable[str]) -> list[str]:
    allowed = scoped_c_sheets(session)
    items = [str(s).strip() for s in (sheets or []) if str(s).strip()]
    if allowed is None:
        return items
    return [s for s in items if s in allowed]


def _assert_sheet(session: Session, sheet: str, allowed: set[str] | None) -> None:
    name = str(sheet or "").strip()
    if not name:
        raise HTTPException(status_code=400, detail="sheet_name wajib diisi.")
    if allowed is None:
        return
    if name not in allowed:
        raise HTTPException(
            status_code=403,
            detail=f"Akses ditolak: sheet '{name}' di luar scope user.",
        )


def assert_b_sheet(session: Session, sheet: str) -> None:
    _assert_sheet(session, sheet, scoped_b_sheets(session))


def assert_c_sheet(session: Session, sheet: str) -> None:
    _assert_sheet(session, sheet, scoped_c_sheets(session))


_DAY_SUFFIX_RE = re.compile(r"(\d{1,2})\s*$")


def operational_sheet(date_value: str, shift: str) -> str:
    day_raw = str(date_value or "").strip()
    shift_raw = str(shift or "").strip()

    if not day_raw or not shift_raw:
        raise HTTPException(status_code=422, detail="date dan shift wajib diisi.")

    m = _DAY_SUFFIX_RE.search(day_raw)
    if not m:
        raise HTTPException(
            status_code=422, detail=f"Format date tidak valid: {day_raw!r}",
        )
    day = m.group(1).zfill(2)

    shift_clean = shift_raw.upper()
    if shift_clean.startswith("S"):
        shift_clean = shift_clean[1:]
    shift_clean = shift_clean.strip()
    if not shift_clean.isdigit():
        raise HTTPException(
            status_code=422, detail=f"Format shift tidak valid: {shift_raw!r}",
        )
    return f"{day} S{shift_clean}"


def sheet_from_record_id(record_id: str) -> str:
    value = str(record_id or "").strip()
    if ":" not in value:
        raise HTTPException(
            status_code=422,
            detail="record_id harus NAMA_SHEET:ROW_NUMBER.",
        )
    sheet = value.rsplit(":", 1)[0].strip()
    if not sheet:
        raise HTTPException(
            status_code=422,
            detail="record_id tidak menyertakan nama sheet.",
        )
    return sheet


__all__ = [
    "scoped_b_sheets", "scoped_c_sheets",
    "filter_b", "filter_c",
    "assert_b_sheet", "assert_c_sheet",
    "operational_sheet", "sheet_from_record_id",
]