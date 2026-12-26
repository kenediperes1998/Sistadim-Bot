# /home/nitesane98/Documents/Sistadim-ERP/src/formatters/template_formatter.py

"""Report message templates for ChatBot-MPA.

Single source of truth ada di src.ui (response_format): map judul/emoji dan
pembangun header `report_block`. Modul ini hanya fasade kompatibilitas agar
pemanggil lama (output_formatter) tidak berubah.
"""

from src.ui import (
    REPORT_TITLE_EMOJI,
    REPORT_TITLES,
    report_block,
    report_emoji,
    report_title,
)


def get_report_title(report_type: str) -> str:
    """Return the WhatsApp title for a report type."""

    return report_title(report_type)


def build_report_template(
    report_type: str,
    body: str,
) -> str:
    """
    Build the final WhatsApp report message.
    """

    emoji = report_emoji(report_type)
    title = get_report_title(report_type)

    return report_block(emoji, title, body)