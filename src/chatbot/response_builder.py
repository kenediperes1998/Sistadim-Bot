# /home/nitesane98/Documents/Sistadim-ERP/src/chatbot/response_builder.py

from typing import Any

from src.formatters.output_formatter import format_output
from src.models.output import OutputResponse


class ResponseBuilder:
    """Build final application response from business results."""

    def build(
        self,
        report_type: str,
        result: Any,
    ) -> OutputResponse:
        content = format_output(
            report_type,
            result,
        )

        return OutputResponse(
            report_type=str(report_type or "").strip().lower(),
            content=content,
            data=result,
        )

    def build_from_command_result(
        self,
        command: str,
        result: Any,
    ) -> OutputResponse:
        report_type = self._resolve_report_type(command)

        return self.build(
            report_type,
            result,
        )

    @staticmethod
    def _resolve_report_type(command: str) -> str:
        mapping = {
            "laporan pengiriman": "delivery",
            "laporan produksi": "production",
            "laporan piutang": "receivable",
            "list belum pembayaran": "unpaid",
            "invoice jatuh tempo": "due_today",
        }

        normalized = str(command or "").strip().lower()

        if normalized not in mapping:
            raise ValueError(
                f"Command tidak dikenali: {command}"
            )

        return mapping[normalized]