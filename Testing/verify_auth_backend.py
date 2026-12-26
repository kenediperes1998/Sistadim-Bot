#!/usr/bin/env python3
"""scripts/verify_auth_backend.py

Verifikasi bahwa authentication / authorization / security menggunakan
PostgreSQL (schema `security.*`) — BUKAN Google Sheets.

Aturan:
  - Tidak menulis SQL manual.
  - Tidak mengubah state apa pun (read-only).
  - Tidak memerlukan Google Sheets credential.
  - Exit code 0 = semua check PASS.

Penggunaan:
  python -m scripts.verify_auth_backend
  python -m scripts.verify_auth_backend --verbose
"""
from __future__ import annotations

import argparse
import ast
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

_FORBIDDEN_SHEETS_IMPORTS = {
    "src.sync.sheets_client",
    "src.database.gateways.google_sheets_api",
}

_AUTH_SCOPE_FILES = (
    "src/auth/authentication.py",
    "src/auth/authorization.py",
    "src/auth/auth_service.py",
    "src/auth/runtime.py",
    "src/auth/dependencies.py",
    "src/auth/session.py",
    "src/auth/jwt.py",
    "src/auth/access.py",
    "src/auth/rbac.py",
    "src/auth/scope.py",
    "src/security/middleware.py",
    "api/routes/auth.py",
    "api/routes/core_live.py",
    "api/routes/registration.py",
    "api/routes/users.py",
)


class Check:
    def __init__(self) -> None:
        self.failures: list[str] = []
        self.passes: list[str] = []

    def ok(self, message: str) -> None:
        self.passes.append(message)
        print(f"  \u2713 {message}")

    def fail(self, message: str) -> None:
        self.failures.append(message)
        print(f"  \u2717 {message}")

    def assert_eq(self, actual, expected, message: str) -> None:
        if actual == expected:
            self.ok(f"{message} (got {actual!r})")
        else:
            self.fail(f"{message}: expected {expected!r}, got {actual!r}")


def _gateway_class_name(client) -> str:
    return type(client).__name__


def check_gateway() -> Check:
    check = Check()
    print("\n[1] Gateway singleton")
    from src.database.connection import get_database_client
    client = get_database_client()
    check.assert_eq(_gateway_class_name(client), "PostgresGateway", "gateway class")
    try:
        health = client.health()
        check.assert_eq(health.get("status"), "ok", "gateway health")
    except Exception as exc:
        check.fail(f"gateway health error: {exc}")
    return check


def check_auth() -> Check:
    check = Check()
    print("\n[2] Authentication \u2192 repository \u2192 gateway")
    from src.auth.authentication import Authentication
    auth = Authentication()
    check.assert_eq(auth.repository.worksheet_name, "dB_users", "auth.repository.worksheet")
    check.assert_eq(auth.repository.source, "A", "auth.repository.source")
    check.assert_eq(
        _gateway_class_name(auth.repository.client), "PostgresGateway",
        "auth.repository.client",
    )
    return check


def check_authz() -> Check:
    check = Check()
    print("\n[3] Authorization \u2192 repositories \u2192 gateway")
    from src.auth.authorization import Authorization
    authz = Authorization()
    for name in (
        "users", "role_repository", "permissions",
        "user_roles", "role_permissions", "scopes",
    ):
        repo = getattr(authz, name)
        check.assert_eq(
            _gateway_class_name(repo.client), "PostgresGateway",
            f"authz.{name}.client",
        )
    return check


def check_runtime() -> Check:
    check = Check()
    print("\n[4] Runtime singletons")
    from src.auth.runtime import (
        auth_service, authorization, session_manager, access_manager,
    )
    check.assert_eq(
        _gateway_class_name(auth_service.authentication.repository.client),
        "PostgresGateway", "auth_service.authentication.client",
    )
    check.assert_eq(
        _gateway_class_name(authorization.users.client),
        "PostgresGateway", "runtime.authorization.users.client",
    )
    check.assert_eq(
        type(session_manager).__name__, "SessionManager",
        "runtime.session_manager",
    )
    check.assert_eq(
        type(auth_service).__name__, "AuthService", "runtime.auth_service",
    )
    check.assert_eq(
        type(access_manager).__name__, "AccessManager", "runtime.access_manager",
    )
    return check


def check_route_singleton() -> Check:
    check = Check()
    print("\n[5] API route singleton wiring")
    from api.routes.core_live import _sessions, _access
    from src.auth.runtime import auth_service, access_manager
    check.assert_eq(id(_sessions), id(auth_service), "_sessions is auth_service")
    check.assert_eq(id(_access), id(access_manager), "_access is access_manager")
    return check


def check_no_sheets_imports() -> Check:
    check = Check()
    print("\n[6] No Sheets client imports in auth scope")
    for rel in _AUTH_SCOPE_FILES:
        full = ROOT / rel
        if not full.is_file():
            check.fail(f"file missing: {rel}")
            continue
        tree = ast.parse(full.read_text(encoding="utf-8"))
        found: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                if node.module in _FORBIDDEN_SHEETS_IMPORTS:
                    found.add(node.module)
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name in _FORBIDDEN_SHEETS_IMPORTS:
                        found.add(alias.name)
        if found:
            check.fail(f"{rel}: imports {sorted(found)}")
        else:
            check.ok(f"{rel}: no Sheets import")
    return check


def check_pg_dsn() -> Check:
    check = Check()
    print("\n[7] PG DSN configuration")
    from src.config.settings import settings
    dsn = str(settings.pg_dsn or "").strip()
    if not dsn:
        check.fail("settings.pg_dsn is empty")
    elif not dsn.startswith(("postgresql://", "postgresql+psycopg://", "postgresql+psycopg2://")):
        check.fail(f"settings.pg_dsn is not a PostgreSQL DSN: {dsn[:40]!r}")
    else:
        safe = dsn.split("@", 1)[-1] if "@" in dsn else dsn
        check.ok(f"settings.pg_dsn is a PostgreSQL DSN (host: {safe})")
    return check


def check_auth_tables_exist() -> Check:
    check = Check()
    print("\n[8] security.* tables present (via gateway HEADERS)")
    from src.database.connection import get_database_client
    client = get_database_client()
    expected = {
        "dB_users": "users",
        "dB_role": "role",
        "dB_permission": "permission",
        "dB_user_role": "user_role",
        "dB_role_permission": "role_permission",
        "dB_user_scope": "user_scope",
        "dB_setting": "setting",
    }
    for ws, tbl in expected.items():
        try:
            headers = client.request(
                "HEADERS", ws, source="A", worksheet=ws,
            ) or []
            if headers:
                check.ok(f"{ws} \u2192 security.{tbl}: {len(headers)} kolom")
            else:
                check.fail(f"{ws} \u2192 security.{tbl}: header kosong")
        except Exception as exc:
            check.fail(f"{ws} \u2192 security.{tbl}: {exc}")
    return check


def check_sheets_credential_coupling() -> Check:
    check = Check()
    print("\n[9] Sheets credential coupling (finding F-AUTH-02)")
    from src.config.settings import settings
    path = Path(settings.google_service_account_file)
    if path.is_file():
        check.ok(f"google_service_account_file exists: {path}")
    else:
        check.fail(
            f"google_service_account_file missing: {path} "
            f"(deployment PostgreSQL-only tetap bisa start, karena "
            f"validasi sudah ditunda ke pemakai)"
        )
    return check


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verbose", "-v", action="store_true")
    parser.parse_args()

    all_checks: list[Check] = [
        check_gateway(),
        check_auth(),
        check_authz(),
        check_runtime(),
        check_route_singleton(),
        check_no_sheets_imports(),
        check_pg_dsn(),
        check_auth_tables_exist(),
        check_sheets_credential_coupling(),
    ]

    total_pass = sum(len(c.passes) for c in all_checks)
    total_fail = sum(len(c.failures) for c in all_checks)

    print(f"\n{'=' * 60}")
    print(f"Total: {total_pass} PASS, {total_fail} FAIL")
    print("=" * 60)

    if total_fail:
        print("\nFailures:")
        for c in all_checks:
            for f in c.failures:
                print(f"  - {f}")
        return 1
    print("\nSemua verifikasi LULUS: auth/authz/security menggunakan PostgreSQL.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())