# /home/nitesane98/Documents/Sistadim-ERP/src/auth/session.py
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import secrets
from threading import RLock

from src.auth.jwt import JWTCodec
from src.auth.settings_loader import security_settings


@dataclass(frozen=True)
class Session:
    session_id: str
    user_id: str
    username: str
    role_id: str
    created_at: datetime
    expires_at: datetime
    sender: str | None
    token: str

    @property
    def is_expired(self) -> bool:
        return datetime.now(timezone.utc) >= self.expires_at


class SessionManager:
    """
    Runtime session manager.

    Session tetap terikat dengan server-side session_id/jti sehingga
    token yang valid secara kriptografis tetapi sudah direvoke tidak
    dapat digunakan kembali.

    Batasan keamanan:
        - revoked set dibatasi (anti memory leak)
        - thread-safe
        - revoke_by_user() untuk logout semua device
    """

    _MAX_REVOKED = 10_000

    def __init__(
        self,
        ttl_seconds: int | None = None,
        jwt_codec: JWTCodec | None = None,
        settings=None,
    ):
        if ttl_seconds is None:
            loader = settings or security_settings
            ttl_seconds = loader.session_timeout_seconds()

        self.ttl_seconds = int(ttl_seconds)

        if self.ttl_seconds <= 0:
            raise ValueError("TTL session harus lebih besar dari 0.")

        self.jwt = jwt_codec or JWTCodec()

        self._sessions: dict[str, Session] = {}
        self._sender_sessions: dict[str, str] = {}
        self._revoked: set[str] = set()
        self._lock = RLock()

    # ------------------------------------------------------------------ #
    # Create
    # ------------------------------------------------------------------ #

    def create(self, user: dict, sender: str | None = None) -> Session:
        now = datetime.now(timezone.utc)
        expires_at = now + timedelta(seconds=self.ttl_seconds)
        session_id = secrets.token_urlsafe(32)

        token = self.jwt.encode(
            {
                "jti": session_id,
                "sub": str(user["user_id"]),
                "usr": str(user.get("username", "")),
            }
        )

        session = Session(
            session_id=session_id,
            user_id=str(user["user_id"]),
            username=str(user.get("username", "")),
            role_id=str(user.get("role_id", "")),
            created_at=now,
            expires_at=expires_at,
            sender=(
                str(sender).strip()
                if sender is not None and str(sender).strip()
                else None
            ),
            token=token,
        )

        with self._lock:
            self._sessions[session.session_id] = session
            if session.sender:
                old_sid = self._sender_sessions.get(session.sender)
                if old_sid and old_sid != session.session_id:
                    self._revoke_locked(old_sid)
                self._sender_sessions[session.sender] = session.session_id

        return session

    # ------------------------------------------------------------------ #
    # Get
    # ------------------------------------------------------------------ #

    def get(self, session_id: str | None) -> Session | None:
        sid = str(session_id or "").strip()
        if not sid:
            return None

        with self._lock:
            if sid in self._revoked:
                return None
            session = self._sessions.get(sid)

        if session is None:
            return None

        if session.is_expired:
            self.revoke(sid)
            return None

        try:
            claims = self.jwt.decode(session.token)
        except Exception:
            self.revoke(sid)
            return None

        if str(claims.get("jti", "")) != session.session_id:
            self.revoke(sid)
            return None

        if str(claims.get("sub", "")) != session.user_id:
            self.revoke(sid)
            return None

        return session

    def get_by_token(self, token: str | None) -> Session | None:
        raw_token = str(token or "").strip()
        if not raw_token:
            return None

        try:
            claims = self.jwt.decode(raw_token)
        except Exception:
            return None

        sid = str(claims.get("jti", "")).strip()
        if not sid:
            return None

        session = self.get(sid)
        if session is None:
            return None

        if not secrets.compare_digest(session.token, raw_token):
            return None

        return session

    def get_by_sender(self, sender: str | None) -> Session | None:
        key = str(sender or "").strip()
        if not key:
            return None

        with self._lock:
            session_id = self._sender_sessions.get(key)

        if not session_id:
            return None

        return self.get(session_id)

    # ------------------------------------------------------------------ #
    # Bind / Revoke
    # ------------------------------------------------------------------ #

    def bind_sender(self, sender: str, session_id: str) -> bool:
        session = self.get(session_id)
        if session is None:
            return False

        key = str(sender or "").strip()
        if not key:
            return False

        with self._lock:
            old_sid = self._sender_sessions.get(key)
            if old_sid and old_sid != session_id:
                self._revoke_locked(old_sid)
            self._sender_sessions[key] = session_id

        return True

    def revoke(self, session_id: str | None) -> bool:
        sid = str(session_id or "").strip()
        if not sid:
            return False
        with self._lock:
            return self._revoke_locked(sid)

    def revoke_by_user(self, user_id: str | None) -> int:
        """Revoke SEMUA session milik user (logout everywhere)."""
        uid = str(user_id or "").strip()
        if not uid:
            return 0

        with self._lock:
            targets = [
                sid
                for sid, session in self._sessions.items()
                if session.user_id == uid
            ]
            for sid in targets:
                self._revoke_locked(sid)
            return len(targets)

    def _revoke_locked(self, sid: str) -> bool:
        session = self._sessions.pop(sid, None)

        self._revoked.add(sid)
        if len(self._revoked) > self._MAX_REVOKED:
            drop = len(self._revoked) - (self._MAX_REVOKED // 2)
            for _ in range(drop):
                try:
                    self._revoked.pop()
                except KeyError:
                    break

        for sender, mapped_sid in list(self._sender_sessions.items()):
            if mapped_sid == sid:
                self._sender_sessions.pop(sender, None)

        return session is not None

    # ------------------------------------------------------------------ #
    # Introspection
    # ------------------------------------------------------------------ #

    def active_count(self) -> int:
        with self._lock:
            return len(self._sessions)