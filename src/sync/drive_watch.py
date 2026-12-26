# /home/nitesane98/Documents/Sistadim-ERP/src/sync/drive_watch.py
"""Drive notification / revision polling."""
from __future__ import annotations

import logging
from datetime import datetime, timezone

from sqlalchemy import text
from sqlalchemy.engine import Engine

from .mapping import MAPPINGS
from .sheets_client import SheetsClient

log = logging.getLogger(__name__)


class DriveWatcher:
    """Deteksi perubahan sheet via Drive revision token.

    Google Drive push notification memerlukan endpoint webhook yang
    akan menerima X-Goog-Resource-State. Karena kita tidak menambah
    API route (di luar cakupan), kita memakai polling revisi
    spreadsheet secara periodik.
    """

    def __init__(self, engine: Engine,
                 sheets_by_source: dict[str, SheetsClient]):
        self.engine = engine
        self.sheets = sheets_by_source

    def changed_sheets(self) -> list[str]:
        changed: list[str] = []
        for source, client in self.sheets.items():
            try:
                current = self._drive_revision(client.spreadsheet_id)
            except Exception as exc:  # noqa: BLE001
                log.warning("Gagal ambil revisi source %s: %s", source, exc)
                continue
            for m in MAPPINGS:
                if m.source != source:
                    continue
                last = self._last_revision(source, m.sheet)
                if last != current:
                    changed.append(m.sheet)
                    self._save_revision(source, m.sheet, current)
        return changed

    def _drive_revision(self, spreadsheet_id: str) -> str:
        # Revisi dapat diambil dari metadata Drive (changes.getStartPageToken
        # + polling) atau dari nama file + modifiedTime. Untuk kesederhanaan,
        # kita pakai versi ringkas dari file metadata.
        from googleapiclient.discovery import build
        from .config import GOOGLE_CREDENTIALS, GOOGLE_SHEETS_SCOPES
        from google.oauth2 import service_account

        creds = service_account.Credentials.from_service_account_file(
            str(GOOGLE_CREDENTIALS), scopes=GOOGLE_SHEETS_SCOPES
        )
        drive = build("drive", "v3", credentials=creds, cache_discovery=False)
        meta = drive.files().get(
            fileId=spreadsheet_id, fields="modifiedTime,version"
        ).execute()
        return f"{meta.get('modifiedTime', '')}:{meta.get('version', '')}"

    def _last_revision(self, source: str, sheet: str) -> str | None:
        with self.engine.connect() as conn:
            row = conn.execute(
                text(
                    "SELECT revision_token FROM sync.sheet_state "
                    "WHERE source=:s AND sheet_name=:sh"
                ),
                {"s": source, "sh": sheet},
            ).fetchone()
        return str(row[0]) if row else None

    def _save_revision(self, source: str, sheet: str, token: str) -> None:
        with self.engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO sync.sheet_state(source, sheet_name, revision_token) "
                    "VALUES (:s, :sh, :r) "
                    "ON CONFLICT (source, sheet_name) DO UPDATE SET "
                    "revision_token = EXCLUDED.revision_token"
                ),
                {"s": source, "sh": sheet, "r": token},
            )


__all__ = ["DriveWatcher"]