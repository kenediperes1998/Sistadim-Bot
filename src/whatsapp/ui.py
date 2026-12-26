# /home/nitesane98/Documents/Sistadim-ERP/src/whatsapp/ui.py
"""Single source of truth for WhatsApp UI messages (facade).

Modul ini dulu berisi seluruh literal teks menu WhatsApp. Agar format
terpusat dan mudah diuji, teks kanonik sekarang tinggal di src/ui
(emojis, mobile, response_format, templates). Kelas WhatsAppUI di sini
tetap ada sebagai facade kompatibel agar pemanggil lama
(from src.whatsapp.ui import WhatsAppUI) tidak berubah.

Output modul ini IDENTIK dengan versi sebelumnya.
"""

from __future__ import annotations

from src.ui import templates


class WhatsAppUI:
    @staticmethod
    def welcome() -> str:
        return templates.welcome()

    @staticmethod
    def main_menu() -> str:
        return templates.main_menu()

    @staticmethod
    def operational_menu() -> str:
        return templates.operational_menu()

    @staticmethod
    def data_menu(title: str, items: list[str]) -> str:
        return templates.data_menu(title, items)

    @staticmethod
    def crud_menu() -> str:
        return templates.crud_menu()