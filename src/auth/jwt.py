# /home/nitesane98/Documents/Sistadim-ERP/src/auth/jwt.py
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from typing import Any

from src.config.settings import settings


class JWTError(Exception):
    """Base error untuk kegagalan JWT."""


class JWTExpiredError(JWTError):
    """Token sudah kedaluwarsa."""


class JWTInvalidSignatureError(JWTError):
    """Signature token tidak cocok."""


class JWTMalformedError(JWTError):
    """Format token tidak valid."""


class JWTCodec:
    """JWT HS256 internal untuk server-side session."""

    ALGORITHM = "HS256"

    def __init__(self, secret: str | bytes | None = None, *, algorithm: str | None = None, expires_in: int | None = None):
        configured = secret if secret is not None else settings.jwt_secret
        if isinstance(configured, bytes):
            raw = configured
        else:
            raw = str(configured or "").strip().encode("utf-8")
        if len(raw) < 32:
            raise RuntimeError("JWT_SECRET_KEY wajib dikonfigurasi dan minimal 32 karakter.")

        self.secret = raw
        self.algorithm = algorithm or settings.jwt_algorithm
        if self.algorithm != self.ALGORITHM:
            raise RuntimeError("JWT_ALGORITHM harus HS256.")

        ttl = expires_in if expires_in is not None else int(settings.jwt_expire_minutes) * 60
        if int(ttl) <= 0:
            raise RuntimeError("JWT_EXPIRE_MINUTES harus lebih besar dari 0.")
        self.expires_in = int(ttl)

    def encode(self, payload: dict[str, Any]) -> str:
        if not isinstance(payload, dict):
            raise JWTMalformedError("payload harus dict")
        if not str(payload.get("sub") or "").strip():
            raise JWTMalformedError("sub wajib diisi")
        if not str(payload.get("jti") or "").strip():
            raise JWTMalformedError("jti wajib diisi")

        now = int(time.time())
        body = dict(payload)
        body.setdefault("iat", now)
        body.setdefault("exp", now + self.expires_in)

        header = {"alg": self.algorithm, "typ": "JWT"}
        header_b64 = self._b64url_encode(json.dumps(header, separators=(",", ":"), sort_keys=True).encode())
        body_b64 = self._b64url_encode(json.dumps(body, separators=(",", ":"), default=str, sort_keys=True).encode())
        signing_input = f"{header_b64}.{body_b64}".encode("ascii")
        signature = hmac.new(self.secret, signing_input, hashlib.sha256).digest()
        return f"{header_b64}.{body_b64}.{self._b64url_encode(signature)}"

    def decode(self, token: str, *, verify_exp: bool = True) -> dict[str, Any]:
        if not isinstance(token, str) or not token:
            raise JWTMalformedError("token kosong")
        parts = token.split(".")
        if len(parts) != 3:
            raise JWTMalformedError("format token tidak valid")

        header_b64, body_b64, signature_b64 = parts
        try:
            header = json.loads(self._b64url_decode(header_b64))
            body = json.loads(self._b64url_decode(body_b64))
            signature = self._b64url_decode(signature_b64)
        except Exception as exc:
            raise JWTMalformedError("gagal decode token") from exc

        if not isinstance(header, dict) or not isinstance(body, dict):
            raise JWTMalformedError("payload token tidak valid")
        if header.get("alg") != self.algorithm or header.get("typ") != "JWT":
            raise JWTError("algoritma/tipe token tidak valid")

        expected = hmac.new(self.secret, f"{header_b64}.{body_b64}".encode("ascii"), hashlib.sha256).digest()
        if not hmac.compare_digest(signature, expected):
            raise JWTInvalidSignatureError("signature tidak valid")

        if not str(body.get("sub") or "").strip() or not str(body.get("jti") or "").strip():
            raise JWTMalformedError("sub/jti token tidak valid")

        if verify_exp:
            try:
                exp = int(body["exp"])
            except (KeyError, TypeError, ValueError) as exc:
                raise JWTMalformedError("exp tidak valid") from exc
            if time.time() >= exp:
                raise JWTExpiredError("token kedaluwarsa")

        return body

    @staticmethod
    def _b64url_encode(data: bytes) -> str:
        return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")

    @staticmethod
    def _b64url_decode(data: str) -> bytes:
        return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))


__all__ = ["JWTCodec", "JWTError", "JWTExpiredError", "JWTInvalidSignatureError", "JWTMalformedError"]
