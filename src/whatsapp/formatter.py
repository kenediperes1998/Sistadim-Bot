# /home/nitesane98/Documents/Sistadim-ERP/src/whatsapp/formatter.py
from src.models.output import OutputResponse
from src.formatters.output_formatter import format_output

def format_whatsapp(response: OutputResponse) -> str:
    if not isinstance(response, OutputResponse):
        raise TypeError("Response WhatsApp harus berupa OutputResponse.")
    return response.content

class WhatsAppFormatter:
    def format(self, report_type, result):
        return format_output(report_type, result)
