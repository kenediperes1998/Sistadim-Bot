# /home/nitesane98/Documents/Sistadim-ERP/src/ai/nlg/__init__.py
"""Natural Language Generation (NLG) untuk ChatBot-MPA.

Melengkapi pipeline NLP (`src/ai/nlu`) dengan pembangkitan teks balasan.
Sumber kebenaran tetap template kanonik di `src/ui` — NLG hanya memilih,
memvariasi, dan (opsional) merangkai ulang lewat Claude untuk pesan
non-kritis (sapaan, bantuan, status ringan).

Kontrak:
    from src.ai.nlg import NLGGenerator, NLGContext

Constraint (berdasarkan data di codebase):
    - Tidak ada I/O transaksi di sini.
    - Tidak menyentuh PostgreSQL / Sheets.
    - Fallback WAJIB menghasilkan template statis `src/ui` bila Claude
      tidak tersedia atau gagal.
"""
from src.ai.nlg.generator import NLGContext, NLGGenerator, NLGResult

__all__ = ["NLGGenerator", "NLGContext", "NLGResult"]