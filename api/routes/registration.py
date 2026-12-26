# /home/nitesane98/Documents/Sistadim-ERP/api/routes/registration.py
"""Dashboard self-registration reuses the existing onboarding business policy."""
from __future__ import annotations

import json
from typing import Annotated

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, SecretStr, StringConstraints, ValidationError
from starlette.concurrency import run_in_threadpool

from src.auth.password import PasswordHasher
from src.database.exceptions import DatabaseValidationError, DuplicateRecordError
from src.services.user_service import UserService

router = APIRouter(prefix="/auth", tags=["Auth"])
service = UserService()
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]


class SignupRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    nama: Text
    jabatan: Text
    username: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
    nomor_whatsapp: Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^\+?[0-9][0-9 ()-]{7,24}$")]
    password: SecretStr = Field(min_length=6, max_length=256)
    confirm_password: SecretStr = Field(min_length=6, max_length=256)


@router.get("/registration-options")
def registration_options():
    try:
        roles = service.registration_roles()
    except Exception:
        # Neither provider exception text nor credentials belong in this API.
        raise HTTPException(503, "Daftar jabatan belum tersedia. Coba kembali nanti.") from None
    return {"ok": True, "data": {"roles": [
        {"name": str(role["role_name"])} for role in roles if role.get("role_name")
    ]}}


@router.post("/signup", status_code=201)
async def signup(request: Request):
    # Parse explicitly so Pydantic's default error response cannot echo passwords.
    raw = bytearray()
    async for chunk in request.stream():
        raw.extend(chunk)
        if len(raw) > 8192:
            raise HTTPException(413, "Formulir terlalu besar.")
    try:
        payload = SignupRequest.model_validate(json.loads(raw))
    except (ValueError, ValidationError):
        raise HTTPException(422, "Formulir tidak valid. Periksa semua kolom dan nomor WhatsApp.") from None
    password = payload.password.get_secret_value()
    confirm_password = payload.confirm_password.get_secret_value()
    try:
        PasswordHasher.validate_strength(password)
    except (ValueError, TypeError):
        raise HTTPException(422, "Password minimal 6 karakter tanpa spasi di awal atau akhir.") from None
    if password != confirm_password:
        raise HTTPException(422, "Konfirmasi password tidak sama.")
    try:
        user = await run_in_threadpool(
            service.register_user,
            nama=payload.nama, jabatan=payload.jabatan, username=payload.username,
            nomor_whatsapp=payload.nomor_whatsapp,
            password=password, confirm_password=confirm_password,
        )
    except DuplicateRecordError:
        raise HTTPException(409, "Username atau nomor WhatsApp sudah terdaftar.") from None
    except (DatabaseValidationError, ValueError):
        raise HTTPException(422, "Pendaftaran ditolak. Periksa isian dan pilih jabatan yang tersedia.") from None
    except Exception:
        # A write may have completed: don't promise that retry is safe.
        raise HTTPException(503, "Status pendaftaran belum dapat dipastikan. Hubungi administrator sebelum mengulang.") from None
    status = str(user.get("status") or "").upper()
    return {"ok": True, "data": {"status": status}, "message": (
        "Akun dibuat. Tunggu persetujuan administrator sebelum masuk."
        if status == "PENDING" else
        "Akun dibuat. Silakan masuk." if status == "AKTIF" else
        "Pendaftaran diterima. Hubungi administrator untuk status akun."
    )}
