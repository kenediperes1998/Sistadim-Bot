# /home/nitesane98/Documents/Sistadim-ERP/src/whatsapp/formatters/error_formatter.py
def format_error(message, code="ERROR"):
    return f"{code}: {str(message or '').strip()}"
