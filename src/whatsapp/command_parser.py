# /home/nitesane98/Documents/Sistadim-ERP/src/whatsapp/command_parser.py
from dataclasses import dataclass
from datetime import datetime


@dataclass
class WhatsAppCommand:
    command: str
    parameter: str | None = None
    raw_text: str | None = None
    parameter_type: str | None = None
    entity: str | None = None
    record_id: str | None = None
    data: dict | None = None


VALID_COMMANDS = {
    "laporan pengiriman",
    "laporan produksi",
    "laporan penjualan",
    "laporan piutang",
    "laporan pembayaran",
    "list belum pembayaran",
    "invoice jatuh tempo",
}
PARAMETER_COMMANDS = {
    "laporan pengiriman", "laporan produksi", "laporan penjualan",
    "laporan piutang", "laporan pembayaran", "laporan transaksi",
}


def _normalize_message(message: str) -> str:
    return " ".join(message.strip().lower().split())


def _parse_parameter(value: str):
    value = value.strip()
    if value in {"hari ini", "today"}:
        return value, "today"
    if value in {"kemarin", "kemaren", "yesterday"}:
        return value, "yesterday"
    try:
        datetime.strptime(value, "%d-%m-%Y")
        return value, "date"
    except ValueError:
        pass
    if value.startswith("bulan "):
        month = value[6:].strip()
        try:
            datetime.strptime(month, "%m-%Y")
            return month, "month"
        except ValueError:
            raise ValueError("Parameter bulan harus MM-YYYY.")
    if value.startswith("tahun "):
        year = value[6:].strip()
        if len(year) == 4 and year.isdigit():
            return year, "year"
        raise ValueError("Parameter tahun harus YYYY.")
    return value, "name"


def parse_command(message: str) -> WhatsAppCommand:
    if not isinstance(message, str):
        raise ValueError("Command harus berupa teks.")
    message = _normalize_message(message)
    if not message:
        raise ValueError("Command tidak boleh kosong.")
    if message in VALID_COMMANDS:
        return WhatsAppCommand(command=message)
    if message == "laporan transaksi":
        return WhatsAppCommand(command="laporan penjualan", parameter="hari ini", parameter_type="today")
    for command in PARAMETER_COMMANDS:
        prefix = command + " "
        if not message.startswith(prefix):
            continue
        parameter = message[len(prefix):].strip()
        if not parameter:
            raise ValueError("Parameter tidak boleh kosong.")
        value, parameter_type = _parse_parameter(parameter)
        if command == "laporan transaksi":
            command = "laporan penjualan"
        if command in {"laporan pengiriman", "laporan produksi"} and parameter_type not in {"today", "date"}:
            raise ValueError("Parameter harus Hari ini atau DD-MM-YYYY.")
        return WhatsAppCommand(command=command, parameter=value, parameter_type=parameter_type)
    raise ValueError("Command tidak dikenali.")


# FIX D-01: fungsi ini dipindahkan dari src/chatbot/command_parser.py agar
# file canonical ini menjadi satu-satunya sumber perilaku parser.
def is_report_command(command: str) -> bool:
    """Cek apakah command adalah report command."""
    return command in {
        "laporan pengiriman",
        "laporan produksi",
        "laporan piutang",
        "laporan pembayaran",
        "list belum pembayaran",
        "invoice jatuh tempo",
        "laporan",
    }


def is_crud_command(command: str) -> bool:
    """Cek apakah command adalah CRUD command."""
    return command in {"create", "read", "update", "delete"}


__all__ = [
    "parse_command",
    "WhatsAppCommand",
    "is_report_command",
    "is_crud_command",
]