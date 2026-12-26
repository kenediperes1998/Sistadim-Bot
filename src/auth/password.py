# /home/nitesane98/Documents/Sistadim-ERP/src/auth/password.py
from __future__ import annotations

import hashlib
import hmac
import secrets
import unicodedata


class PasswordHasher:
    """
    Utility hashing password menggunakan PBKDF2-HMAC-SHA256.

    Format hash yang dihasilkan:
        pbkdf2_sha256$<iterations>$<salt_hex>$<derived_key_hex>

    Contoh:
        pbkdf2_sha256$310000$9f3244d0...b1ebbe8$b635dbc8...a8690

    Kompatibel dengan kolom dB_users.password_hash (Spreadsheet A).
    """

    # ------------------------------------------------------------------ #
    # Konstanta
    # ------------------------------------------------------------------ #

    ALGORITHM = "pbkdf2_sha256"
    ITERATIONS = 310_000
    SALT_LENGTH = 32
    DEFAULT_MIN_LENGTH = 6

    # ------------------------------------------------------------------ #
    # Hashing
    # ------------------------------------------------------------------ #

    @classmethod
    def hash_password(cls, password: str) -> str:
        """
        Menghasilkan hash PBKDF2-HMAC-SHA256 dari password.

        Args:
            password: password plaintext.

        Returns:
            String hash dengan format:
                pbkdf2_sha256$<iterations>$<salt_hex>$<derived_key_hex>

        Raises:
            TypeError: jika password bukan string.
            ValueError: jika password kosong.
        """
        if not isinstance(password, str):
            raise TypeError("password harus berupa string.")

        if not password:
            raise ValueError("password tidak boleh kosong.")

        salt = secrets.token_bytes(cls.SALT_LENGTH)

        derived_key = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            salt,
            cls.ITERATIONS,
        )

        return (
            f"{cls.ALGORITHM}${cls.ITERATIONS}$"
            f"{salt.hex()}${derived_key.hex()}"
        )

    # ------------------------------------------------------------------ #
    # Verifikasi
    # ------------------------------------------------------------------ #

    @classmethod
    def verify_password(
        cls,
        password: str,
        encoded: str,
    ) -> bool:
        """
        Memverifikasi password terhadap hash yang tersimpan.

        Menggunakan hmac.compare_digest untuk mencegah timing attack.

        Args:
            password: password plaintext yang akan diverifikasi.
            encoded: hash tersimpan (format `pbkdf2_sha256$...`).

        Returns:
            True jika cocok, False jika tidak cocok atau format invalid.
        """
        if not isinstance(password, str):
            return False

        if not isinstance(encoded, str) or not encoded:
            return False

        try:
            algorithm, iterations, salt_hex, hash_hex = encoded.split(
                "$",
                3,
            )
        except (ValueError, TypeError):
            return False

        if algorithm != cls.ALGORITHM:
            return False

        try:
            iterations_int = int(iterations)
        except (TypeError, ValueError):
            return False

        if iterations_int <= 0:
            return False

        try:
            salt = bytes.fromhex(salt_hex)
            expected = bytes.fromhex(hash_hex)
        except (ValueError, TypeError):
            return False

        if not salt or not expected:
            return False

        try:
            actual = hashlib.pbkdf2_hmac(
                "sha256",
                password.encode("utf-8"),
                salt,
                iterations_int,
            )
        except (ValueError, TypeError):
            return False

        return hmac.compare_digest(actual, expected)

    # ------------------------------------------------------------------ #
    # Rehash
    # ------------------------------------------------------------------ #

    @classmethod
    def needs_rehash(cls, encoded: str) -> bool:
        """
        Memeriksa apakah hash perlu di-rehash.

        Return True jika:
            - hash kosong / tidak valid
            - algoritma berbeda
            - jumlah iterasi berbeda dari standar saat ini

        Dipakai oleh Authentication.authenticate() untuk melakukan
        rehash transparan setelah login berhasil, sehingga hash lama
        yang lemah otomatis di-upgrade.
        """
        if not isinstance(encoded, str) or not encoded:
            return True

        try:
            algorithm, iterations, _salt_hex, _hash_hex = (
                encoded.split("$", 3)
            )
        except (ValueError, TypeError):
            return True

        if algorithm != cls.ALGORITHM:
            return True

        try:
            iterations_int = int(iterations)
        except (TypeError, ValueError):
            return True

        return iterations_int != cls.ITERATIONS

    # ------------------------------------------------------------------ #
    # Validasi Kekuatan Password
    # ------------------------------------------------------------------ #

    @classmethod
    def validate_strength(
        cls,
        password: str,
        *,
        min_length: int | None = None,
    ) -> None:
        """
        Validasi kekuatan password minimal.

        Aturan:
            - wajib string
            - tidak boleh kosong
            - minimal 6 karakter (default) setelah normalisasi NFKC
            - tidak boleh diawali/diakhiri spasi

        Args:
            password: password plaintext.
            min_length: panjang minimum (default DEFAULT_MIN_LENGTH).

        Raises:
            TypeError: jika password bukan string.
            ValueError: jika password tidak memenuhi syarat.
        """
        if not isinstance(password, str):
            raise TypeError("password harus berupa string.")

        if not password:
            raise ValueError("password tidak boleh kosong.")

        required = (
            cls.DEFAULT_MIN_LENGTH
            if min_length is None
            else int(min_length)
        )

        normalized = unicodedata.normalize("NFKC", password)

        if len(normalized) < required:
            raise ValueError(
                f"password minimal {required} karakter."
            )

        if normalized.strip() != normalized:
            raise ValueError(
                "password tidak boleh diawali/diakhiri spasi."
            )


__all__ = ["PasswordHasher"]