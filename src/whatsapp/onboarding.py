# /home/nitesane98/Documents/Sistadim-ERP/src/whatsapp/onboarding.py
from __future__ import annotations

import re
from src.chatbot.conversation_state import (
    ConversationState,
    ConversationStateManager,
)
from src.database.exceptions import (
    DatabaseValidationError,
    DuplicateRecordError,
)
from src.services.user_service import UserService
from src.config.constants import DEFAULT_REGISTRATION_ROLES

from src.ui import (
    ERR,
    LOGOUT_MSG,
    REGISTRATION_ERRORS,
    SEPARATOR_LIGHT,
    login_success_block,
    registration_cancelled,
    registration_confirm,
    registration_error,
    registration_prompt_nama,
    registration_prompt_password,
    registration_prompt_role,
    registration_prompt_username,
    registration_prompt_wa,
    registration_success,
)
from src.whatsapp.ui import WhatsAppUI


class OnboardingHandler:
    """Onboarding WhatsApp: login atau registration sampai AUTHENTICATED."""

    # Kata kunci untuk mendeteksi niat registrasi
    REGISTRATION_KEYWORDS = re.compile(
        r'\b(daftar|register|registrasi|buat akun|akun baru|'
        r'saya belum punya akun|saya ingin daftar|'
        r'buat baru|mendaftar|sign up|signup)\b',
        re.IGNORECASE
    )

    # Kata kunci untuk logout
    LOGOUT_KEYWORDS = re.compile(
        r'\b(logout|keluar|exit|sign out)\b', re.IGNORECASE
    )

    # Kata kunci untuk batal/kembali
    CANCEL_KEYWORDS = re.compile(
        r'\b(batal|cancel|kembali|back|menu)\b', re.IGNORECASE
    )

    def __init__(
        self,
        auth_service=None,
        authentication=None,
        session_manager=None,
        user_service=None,
        registration_role_id=None,
        access_manager=None,
    ):
        self.auth_service = auth_service
        self.authentication = authentication
        self.session_manager = session_manager
        self.access_manager = access_manager
        self.user_service = user_service or UserService()
        self.states = ConversationStateManager()
        self._usernames: dict[str, str] = {}
        # _login_passwords dipertahankan sebagai compatibility slot.
        # SECURITY: password TIDAK disimpan di sini (lihat handle()).
        self._login_passwords: dict[str, str] = {}
        self._sessions: dict[str, object] = {}
        self._registration: dict[str, dict[str, str]] = {}

    # ====================== DETEKSI INTENT ======================

    @classmethod
    def _is_registration_intent(cls, text: str) -> bool:
        return bool(cls.REGISTRATION_KEYWORDS.search(text))

    @classmethod
    def _is_logout_intent(cls, text: str) -> bool:
        return bool(cls.LOGOUT_KEYWORDS.search(text))

    @classmethod
    def _is_cancel_intent(cls, text: str) -> bool:
        return bool(cls.CANCEL_KEYWORDS.search(text))

    # ====================== PEMBUKA ======================

    def start(self, sender: str) -> str:
        sender = str(sender or "").strip()
        if not sender:
            raise ValueError("Mohon sertakan nomor WhatsApp.")
        self.states.set(sender, ConversationState.WAITING_ACCOUNT)
        return WhatsAppUI.welcome()

    def start_registration(self, sender: str) -> str:
        """Aktifkan flow register langsung untuk nomor yang belum terdaftar."""
        sender = str(sender or "").strip()
        if not sender:
            raise ValueError("Mohon sertakan nomor WhatsApp.")
        self._registration[sender] = {}
        self.states.set(sender, ConversationState.WAITING_REGISTER_NAMA)
        return registration_prompt_nama()

    # ====================== PROMPT LOGIN ======================

    def _get_login_prompt(self) -> str:
        return (
            "*🔐 LOGIN CHATBOT-MPA*\n"
            f"{SEPARATOR_LIGHT}\n"
            "\n"
            "👤 *Langkah 1 dari 2*\n"
            "\n"
            "Silakan masukkan *username* Anda.\n"
            "\n"
            "Contoh: `admin`\n"
            "\n"
            "↩️ Ketik *BATAL* untuk kembali.\n"
            f"{SEPARATOR_LIGHT}"
        )

    def _get_password_prompt(self) -> str:
        return (
            "*🔐 LOGIN CHATBOT-MPA*\n"
            f"{SEPARATOR_LIGHT}\n"
            "\n"
            "🔑 *Langkah 2 dari 2*\n"
            "\n"
            "Silakan masukkan *password* Anda.\n"
            "\n"
            "🔒 Password diproses sebagai data login.\n"
            "\n"
            "↩️ Ketik *BATAL* untuk kembali.\n"
            f"{SEPARATOR_LIGHT}"
        )

    def _get_confirm_prompt(self) -> str:
        return (
            "*🔐 LOGIN SISTADIM*\n"
            f"{SEPARATOR_LIGHT}\n"
            "\n"
            "Silakan konfirmasi password Anda.\n"
            f"{SEPARATOR_LIGHT}\n"
            "\n"
            "Password:"
        )

    # ====================== PROMPT REGISTRASI ======================
    # Prompt memakai template kanonik dari src.ui (katalog 1.6).

    def _get_available_roles(self) -> list[dict]:
        """Daftar role 10 item sesuai katalog 1.6 (termasuk OWNER & Developer)."""
        return [dict(role) for role in DEFAULT_REGISTRATION_ROLES]

    def _role_names(self) -> list[str]:
        return [
            str(role.get("role_name") or "").strip()
            for role in self._get_available_roles()
        ]

    # ====================== HANDLER UTAMA ======================

    def handle(self, sender: str, text: str):
        sender = str(sender or "").strip()
        message = " ".join(str(text or "").strip().split())
        if not sender:
            raise ValueError("Mohon sertakan nomor WhatsApp.")
        state = self.states.get(sender)
        upper = message.upper()

        # ----- HANDLE LOGOUT / CANCEL DI SEMUA STATE -----
        if self._is_logout_intent(message):
            self._logout(sender)
            return self._response(sender, "LOGOUT", LOGOUT_MSG)

        if self._is_cancel_intent(message):
            in_registration = state in {
                ConversationState.WAITING_REGISTER_NAMA,
                ConversationState.WAITING_REGISTER_USERNAME,
                ConversationState.WAITING_REGISTER_PASSWORD,
                ConversationState.WAITING_REGISTER_JABATAN,
                ConversationState.WAITING_REGISTER_WA,
                ConversationState.WAITING_REGISTER_CONFIRM,
            }
            self.states.set(sender, ConversationState.WAITING_ACCOUNT)
            self._registration.pop(sender, None)
            self._usernames.pop(sender, None)
            self._login_passwords.pop(sender, None)
            if in_registration:
                return self._response(
                    sender, "CANCELLED", registration_cancelled()
                )
            return self._response(
                sender, "CANCELLED",
                "↩️ Proses dibatalkan. Silakan pilih:\n"
                "YA - jika sudah punya akun\n"
                "TIDAK - jika belum"
            )

        # ----- STATE AWAL -----
        if state == ConversationState.NEW:
            return None

        # ----- PILIH LOGIN / REGISTRASI -----
        if state == ConversationState.WAITING_ACCOUNT:
            if upper == "YA":
                self.states.set(sender, ConversationState.WAITING_USERNAME)
                return self._response(
                    sender, "WAITING_USERNAME", self._get_login_prompt()
                )
            if upper == "TIDAK" or self._is_registration_intent(message):
                self._registration[sender] = {}
                self.states.set(
                    sender, ConversationState.WAITING_REGISTER_NAMA
                )
                return self._response(
                    sender, "WAITING_REGISTER_NAMA",
                    registration_prompt_nama()
                )
            return self._response(
                sender, "WAITING_ACCOUNT",
                f"{ERR}Mohon balas dengan YA atau TIDAK."
            )

        # ----- LOGIN: USERNAME -----
        if state == ConversationState.WAITING_USERNAME:
            if self._is_registration_intent(message):
                self._registration[sender] = {}
                self.states.set(
                    sender, ConversationState.WAITING_REGISTER_NAMA
                )
                return self._response(
                    sender, "WAITING_REGISTER_NAMA",
                    registration_prompt_nama()
                )

            if not message:
                return self._response(
                    sender, "WAITING_USERNAME",
                    f"{ERR}Username belum diisi.\n\n"
                    + self._get_login_prompt()
                )
            self._usernames[sender] = message
            self.states.set(sender, ConversationState.WAITING_PASSWORD)
            return self._response(
                sender, "WAITING_PASSWORD", self._get_password_prompt()
            )

        # ----- LOGIN: PASSWORD -----
        if state == ConversationState.WAITING_PASSWORD:
            if self._is_registration_intent(message):
                self._registration[sender] = {}
                self.states.set(
                    sender, ConversationState.WAITING_REGISTER_NAMA
                )
                return self._response(
                    sender, "WAITING_REGISTER_NAMA",
                    registration_prompt_nama()
                )
            if not message:
                return self._response(
                    sender, "WAITING_PASSWORD",
                    f"{ERR}Password belum diisi.\n\n"
                    + self._get_password_prompt()
                )
            username = self._usernames.get(sender, "")
            user = self._authenticate(username, message)
            # SECURITY: zero-out plaintext password dari memori sesegera
            # mungkin setelah dipakai.
            message = ""
            self._login_passwords.pop(sender, None)

            if user is None:
                self.states.set(
                    sender, ConversationState.WAITING_USERNAME
                )
                return self._response(
                    sender, "WAITING_USERNAME",
                    f"{ERR}*Login gagal.*\n\n"
                    "Username atau password tidak cocok.\n\n"
                    "Silakan coba lagi.\n\n"
                    + self._get_login_prompt()
                )
            session = self._create_session(user, sender=sender)
            if session is None:
                return self._response(
                    sender, "WAITING_PASSWORD",
                    f"{ERR}Gagal membuat sesi. Mohon coba lagi nanti."
                )
            self._sessions[sender] = session
            self.states.set(sender, ConversationState.AUTHENTICATED)
            response = self._authenticated_response(
                sender, user, username, session, "Login berhasil"
            )
            # ROLE006 = KETUA_PRODUKSI: auto-route ke input produksi.
            role_id = (
                user.get("role_id") if isinstance(user, dict)
                else getattr(user, "role_id", None)
            )
            if str(role_id or "").strip().upper() == "ROLE006":
                response["auto_route"] = "input_produksi"
            return response

        # ----- REGISTRASI: NAMA -----
        if state == ConversationState.WAITING_REGISTER_NAMA:
            if not message:
                return self._response(
                    sender, "WAITING_REGISTER_NAMA",
                    registration_error(REGISTRATION_ERRORS["nama"])
                    + "\n\n"
                    + registration_prompt_nama()
                )
            self._registration[sender]["nama"] = message
            self.states.set(
                sender, ConversationState.WAITING_REGISTER_USERNAME
            )
            return self._response(
                sender, "WAITING_REGISTER_USERNAME",
                registration_prompt_username(
                    f"Nama Lengkap: {message}"
                )
            )

        # ----- REGISTRASI: USERNAME -----
        if state == ConversationState.WAITING_REGISTER_USERNAME:
            if not message:
                return self._response(
                    sender, "WAITING_REGISTER_USERNAME",
                    registration_error(
                        REGISTRATION_ERRORS["username"]
                    )
                    + "\n\n"
                    + registration_prompt_username()
                )
            if self.user_service.has_username(message):
                return self._response(
                    sender, "WAITING_REGISTER_USERNAME",
                    registration_error(
                        REGISTRATION_ERRORS["username_used"]
                    )
                    + "\n\n"
                    + registration_prompt_username()
                )
            self._registration[sender]["username"] = message
            self.states.set(
                sender, ConversationState.WAITING_REGISTER_PASSWORD
            )
            return self._response(
                sender, "WAITING_REGISTER_PASSWORD",
                registration_prompt_password(
                    f"Username: {message}"
                )
            )

        # ----- REGISTRASI: PASSWORD -----
        if state == ConversationState.WAITING_REGISTER_PASSWORD:
            if not message:
                return self._response(
                    sender, "WAITING_REGISTER_PASSWORD",
                    registration_error(
                        REGISTRATION_ERRORS["password"]
                    )
                    + "\n\n"
                    + registration_prompt_password()
                )
            self._registration[sender]["password"] = message
            self.states.set(
                sender, ConversationState.WAITING_REGISTER_JABATAN
            )
            return self._response(
                sender, "WAITING_REGISTER_JABATAN",
                registration_prompt_role(
                    self._role_names(), feedback="Password diterima."
                )
            )

        # ----- REGISTRASI: PILIH JABATAN -----
        if state == ConversationState.WAITING_REGISTER_JABATAN:
            roles = self._get_available_roles()
            if not roles:
                self.states.set(sender, ConversationState.ENDED)
                return self._response(
                    sender, "REGISTRATION_ERROR",
                    f"{ERR}Maaf, saat ini tidak ada jabatan yang tersedia."
                )
            if not message.isdigit() or not (
                1 <= int(message) <= len(roles)
            ):
                return self._response(
                    sender, "WAITING_REGISTER_JABATAN",
                    registration_error(REGISTRATION_ERRORS["role"])
                    + "\n\n"
                    + registration_prompt_role(self._role_names())
                )

            role = roles[int(message) - 1]
            self._registration[sender]["jabatan"] = str(
                role.get("role_name") or ""
            ).strip()
            self._registration[sender]["role_id"] = str(
                role.get("role_id") or ""
            ).strip()
            data = self._registration[sender]
            # Step 5/5: nomor WhatsApp diambil otomatis dari sender, langsung
            # ditampilkan bersama ringkasan konfirmasi (Nama → Username →
            # Password → Jabatan → WA+Konfirmasi). Tidak ada step tambahan
            # "WAITING_REGISTER_WA" yang meminta satu balasan kosong lagi.
            self.states.set(
                sender,
                ConversationState.WAITING_REGISTER_CONFIRM,
            )
            return self._response(
                sender, "WAITING_REGISTER_CONFIRM",
                registration_prompt_wa(
                    sender,
                    feedback=f"Jabatan/Role: {data['jabatan']}",
                )
                + "\n\n"
                + registration_confirm(
                    data.get("nama", ""), data.get("username", ""),
                    data.get("jabatan", ""), sender,
                )
            )

        # ----- REGISTRASI: NOMOR WA (legacy pass-through) -----
        # State lama: bila session masih berada di WAITING_REGISTER_WA
        # (mis. dari versi sebelumnya), langsung lanjut ke konfirmasi.
        if state == ConversationState.WAITING_REGISTER_WA:
            self.states.set(sender, ConversationState.WAITING_REGISTER_CONFIRM)
            data = self._registration.get(sender, {})
            return self._response(
                sender, "WAITING_REGISTER_CONFIRM",
                registration_confirm(
                    data.get("nama", ""), data.get("username", ""),
                    data.get("jabatan", ""), sender,
                )
            )

        # ----- REGISTRASI: KONFIRMASI (SIMPAN/BATAL) -----
        if state == ConversationState.WAITING_REGISTER_CONFIRM:
            data = self._registration.get(sender, {})
            if upper == "BATAL":
                self.states.set(sender, ConversationState.WAITING_ACCOUNT)
                self._registration.pop(sender, None)
                self._usernames.pop(sender, None)
                self._login_passwords.pop(sender, None)
                return self._response(
                    sender, "CANCELLED", registration_cancelled()
                )
            if upper != "SIMPAN":
                return self._response(
                    sender, "WAITING_REGISTER_CONFIRM",
                    f"{ERR}Balas *SIMPAN* untuk menyimpan atau "
                    "*BATAL* untuk membatalkan.\n\n"
                    + registration_confirm(
                        data.get("nama", ""), data.get("username", ""),
                        data.get("jabatan", ""), sender,
                    )
                )
            try:
                user = self.user_service.register_user(
                    nama=data.get("nama", ""),
                    jabatan=data.get("jabatan", ""),
                    username=data.get("username", ""),
                    password=data.get("password", ""),
                    confirm_password=data.get("password", ""),
                    nomor_whatsapp=sender,
                )
                session = self._create_session(user, sender=sender)
                if session is None:
                    raise DatabaseValidationError(
                        "Akun berhasil dibuat, tetapi sesi gagal dibuat."
                    )
            except DuplicateRecordError as exc:
                self.states.set(
                    sender, ConversationState.WAITING_ACCOUNT
                )
                self._registration.pop(sender, None)
                self._usernames.pop(sender, None)
                self._login_passwords.pop(sender, None)
                return self._response(
                    sender, "REGISTRATION_ERROR",
                    f"{ERR}{exc}\n\n"
                    "Silakan login dengan akun yang sudah ada.\n"
                    "Ketik YA untuk login, atau TIDAK untuk "
                    "registrasi ulang."
                )
            except (
                DatabaseValidationError, ValueError, TypeError
            ) as exc:
                return self._response(
                    sender, "REGISTRATION_ERROR",
                    f"{ERR}{exc}\n\nSilakan coba lagi."
                )
            except Exception as exc:
                return self._response(
                    sender, "REGISTRATION_ERROR",
                    f"{ERR}Registrasi gagal: {exc}"
                )

            self._sessions[sender] = session
            self.states.set(sender, ConversationState.AUTHENTICATED)
            success_message = (
                registration_success(
                    str(user.get("user_id") or "-"),
                    data.get("nama", ""), data.get("username", ""),
                    data.get("jabatan", ""), sender,
                )
                + "\n\n"
                + f"{WhatsAppUI.main_menu()}"
            )
            return self._authenticated_response(
                sender, user, data.get("username", ""), session,
                "Registrasi berhasil!",
                message_override=success_message,
            )

        return None

    # ====================== RESPON & UTILITY ======================

    @staticmethod
    def _response(sender: str, status: str, message: str) -> dict:
        return {"status": status, "sender": sender, "message": message}

    def _authenticated_response(
        self, sender, user, username, session, prefix,
        *, message_override=None,
    ):
        nama_lengkap = (
            user.get("nama") if isinstance(user, dict)
            else getattr(user, "nama", "")
        )
        nama_lengkap = str(nama_lengkap or "").strip() or "Pengguna"
        message = message_override
        if message is None:
            message = (
                login_success_block(
                    prefix,
                    nama_lengkap,
                    str(user.get("user_id") or "-"),
                    str(
                        user.get("role_name")
                        or user.get("jabatan")
                        or user.get("role_id")
                        or "-"
                    ),
                )
                + f"{WhatsAppUI.main_menu()}"
            )
        result = {
            "status": "AUTHENTICATED",
            "sender": sender,
            "message": message,
            "user_id": user.get("user_id")
            if isinstance(user, dict)
            else getattr(user, "user_id", None),
            "username": str(username or "").strip(),
            "nama_lengkap": nama_lengkap,
            "display_name": nama_lengkap,
            "role_id": user.get("role_id")
            if isinstance(user, dict)
            else getattr(user, "role_id", None),
        }
        session_id = getattr(session, "session_id", None)
        if session_id:
            result["session_id"] = session_id
        return result

    def _authenticate(self, username: str, password: str):
        try:
            authentication = self.authentication
            if authentication is None and self.auth_service is not None:
                authentication = getattr(
                    self.auth_service, "authentication", None
                )
            if authentication is not None and hasattr(
                authentication, "authenticate"
            ):
                return authentication.authenticate(username, password)
            if self.auth_service is not None and hasattr(
                self.auth_service, "authenticate"
            ):
                return self.auth_service.authenticate(
                    username, password
                )
        except Exception:
            return None
        return None

    def _create_session(self, user, sender: str | None = None):
        manager = self.session_manager
        if manager is None and self.auth_service is not None:
            manager = (
                getattr(self.auth_service, "sessions", None)
                or getattr(self.auth_service, "session_manager", None)
            )
        if manager is None or not hasattr(manager, "create"):
            return None
        try:
            return manager.create(user, sender=sender)
        except TypeError:
            try:
                session = manager.create(user)
                if (
                    session is not None
                    and sender
                    and hasattr(manager, "bind_sender")
                ):
                    manager.bind_sender(sender, session.session_id)
                return session
            except Exception:
                return None
        except Exception:
            return None

    # ====================== AUTO-LOGIN (BARU) ======================

    def auto_login_registered_user(
        self,
        sender: str,
        user: dict | None = None,
        *,
        nomor_whatsapp: str | None = None,
    ) -> dict:
        """
        Auto-login user terdaftar via nomor WhatsApp.

        Nomor WhatsApp adalah identitas yang sudah diverifikasi WhatsApp
        (E2E) dan webhook-secret OpenWA. Bila nomor terdaftar di
        dB_users dengan status AKTIF, langsung buat session — tanpa
        perlu YA/TIDAK atau password.

        Return dict AUTHENTICATED bila sukses, atau
        AUTHENTICATION_REQUIRED bila user non-aktif / gagal.
        """
        sender = str(sender or "").strip()
        if not sender:
            raise ValueError("Mohon sertakan nomor WhatsApp.")

        # Canonical auto-login: Authentication harus memverifikasi nomor
        # terhadap dB_users sebelum session dibuat. Jangan percaya object user
        # hasil lookup caller sebagai credential.
        if self.auth_service is not None:
            if not nomor_whatsapp:
                # Tidak ada nomor terverifikasi — jangan percaya objek user
                # dari caller (bisa X-User-ID spoofing). Minta login manual.
                self.reset(sender)
                return self._response(
                    sender, "AUTHENTICATION_REQUIRED",
                    "⚠️ Tidak ada nomor WhatsApp diverifikasi untuk login otomatis.\n\n"
                    + self._get_login_prompt()
                )
            try:
                auth_result = self.auth_service.login_by_whatsapp(
                    nomor_whatsapp=nomor_whatsapp,
                    sender=sender,
                )
                user = dict(auth_result["user"])
                session = auth_result["session"]
            except PermissionError:
                self.reset(sender)
                pending = False
                try:
                    probe = self.user_service.get_user_by_whatsapp(nomor_whatsapp) or {}
                    pending = (
                        str(probe.get("status") or "").strip().upper() == "PENDING"
                    )
                except Exception:
                    pending = False
                if pending:
                    return self._response(
                        sender, "AUTHENTICATION_REQUIRED",
                        "⏳ Akun Anda menunggu persetujuan administrator.\n\n"
                        "Silakan coba lagi setelah admin menyetujui "
                        "(status AKTIF)."
                    )
                return self._response(
                    sender, "AUTHENTICATION_REQUIRED",
                    f"{ERR}Nomor WhatsApp tidak terdaftar atau akun tidak aktif."
                )
            except RuntimeError:
                raise
        else:
            # Fallback bila auth_service tidak tersedia: gunakan lookup DB
            # via get_user_by_whatsapp langsung (hanya nomor terverifikasi).
            try:
                user = self.user_service.get_user_by_whatsapp(nomor_whatsapp or sender) or {}
            except Exception:
                user = {}
            if not user.get("user_id"):
                self.reset(sender)
                return self._response(
                    sender, "AUTHENTICATION_REQUIRED",
                    f"{ERR}Nomor WhatsApp tidak terdaftar atau akun tidak aktif."
                )
            status = str(user.get("status") or "").strip().upper()
            if status not in {"AKTIF", "ACTIVE", "1", "TRUE"}:
                self.reset(sender)
                return self._response(
                    sender, "AUTHENTICATION_REQUIRED",
                    f"{ERR}Akun tidak aktif. Silakan hubungi administrator."
                )

            existing = None
            if self.session_manager is not None:
                try:
                    existing = self.session_manager.get_by_sender(sender)
                except Exception:
                    existing = None
            if existing is not None and existing.user_id == str(user.get("user_id")):
                session = existing
            else:
                session = self._create_session(user, sender=sender)

        if session is None:
            # Fallback: minta login manual.
            self.states.set(sender, ConversationState.WAITING_USERNAME)
            return self._response(
                sender, "AUTHENTICATION_REQUIRED",
                "⚠️ Gagal membuat sesi otomatis.\n\n"
                + self._get_login_prompt()
            )

        self._sessions[sender] = session
        self.states.set(sender, ConversationState.AUTHENTICATED)

        response = self._authenticated_response(
            sender, user, user.get("username", ""), session,
            "Auto-login via WhatsApp berhasil"
        )
        response["auto_login"] = True
        response["auto_login_via"] = "whatsapp"

        # ROLE006 = KETUA_PRODUKSI: auto-route ke input produksi.
        role_id = str(user.get("role_id") or "").strip().upper()
        if role_id == "ROLE006":
            response["auto_route"] = "input_produksi"

        return response

    # ====================== MARK / RESET ======================

    def mark_authenticated(self, sender: str, session=None) -> None:
        sender = str(sender or "").strip()
        if not sender:
            raise ValueError("Mohon sertakan nomor WhatsApp.")
        self.states.set(sender, ConversationState.AUTHENTICATED)
        if session is not None:
            self._sessions[sender] = session

    def is_authenticated(self, sender: str) -> bool:
        sender = str(sender or "").strip()
        if not sender:
            return False
        if (
            self.states.get(sender)
            != ConversationState.AUTHENTICATED
        ):
            return False

        # [FIX-REQUEST01-STALE-AUTH]
        # State AUTHENTICATED dapat bertahan setelah SessionManager
        # menghapus session karena TTL habis. Tanpa verifikasi
        # session, `is_authenticated` mengembalikan True untuk
        # session yang SUDAH tidak valid. Konsekuensinya:
        #   1. Jalur auto-login di webhook (yang dipicu saat
        #      `not is_authenticated`) TIDAK pernah dieksekusi,
        #      sehingga user tidak bisa login ulang via chat.
        #   2. Greeting handler menampilkan GREETING_ACTIVE tanpa
        #      blok user (session_manager.get_by_sender() = None).
        # Verifikasi session memulihkan kedua perilaku.
        manager = self.session_manager
        if manager is not None:
            try:
                if manager.get_by_sender(sender) is None:
                    return False
            except Exception:
                return False
        return True

    def reset(self, sender: str) -> None:
        sender = str(sender or "").strip()
        if not sender:
            return
        self.states.set(sender, ConversationState.NEW)
        self._usernames.pop(sender, None)
        self._login_passwords.pop(sender, None)
        self._registration.pop(sender, None)
        self._sessions.pop(sender, None)

    def _logout(self, sender: str) -> None:
        """Revoke session server-side lalu bersihkan state."""
        sender = str(sender or "").strip()
        if not sender:
            return

        if self.session_manager is not None:
            try:
                session = self.session_manager.get_by_sender(sender)
                if session is not None:
                    self.session_manager.revoke(session.session_id)
            except Exception:
                pass

        self.reset(sender)

    def get_state(self, sender: str) -> ConversationState:
        return self.states.get(str(sender or "").strip())


__all__ = ["OnboardingHandler"]