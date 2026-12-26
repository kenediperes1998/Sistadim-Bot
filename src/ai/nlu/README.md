# NLU Module SISTADIM

Modul NLU berlapis L1–L4 untuk memperkuat pengenalan semua chat user.

## Prinsip

- **Deterministik dulu, LLM terakhir.**
- **Fail-closed**: kalau ragu → "Perlu verifikasi."
- **LLM tidak pernah mengeksekusi transaksi.**
- **Cache Redis** menahan biaya Gemini.
- **Additive**: tidak mengubah source code di luar directory ini.

## Lapis

| Layer | Modul | Fungsi |
|---|---|---|
| L1 | `normalizer.py` | Normalisasi bahasa Indonesia (singkatan, ejaan, sapaan, angka informal, tanggal relatif) |
| L2a | `pattern` | Resolver `dB_intent_pattern` (di-inject pemanggil) |
| L2b | `fuzzy.py` | Fuzzy matching typo & sinonim |
| L3 | `slot_filler.py` | Ekstraksi slot + completion dari context |
| L4 | `gemini_nlu.py` | Gemini structured output (last resort) + cache Redis |
| Obs | `metrics.py` | Metrics snapshot `/nlu/metrics` |
| — | `pipeline.py` | Orchestrator/facade |
| — | `lexicon.py` | Kamus & knowledge base |

## Pakai Minimal

```python
from src.ai.nlu import NLUPipeline

pipeline = NLUPipeline(
    sheet_provider=lambda: my_sheet_cache(),      # opsional
    product_provider=lambda: my_product_cache(),  # opsional
)

result = pipeline.resolve("kmrn prodksi brp")
# result.intent = "laporan produksi"
# result.slots.date_preset = "yesterday"
# result.layer = "fuzzy"