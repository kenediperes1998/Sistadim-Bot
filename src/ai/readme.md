================================================================
TUJUAN
================================================================

Direktori `src/ai` menyediakan seluruh komponen kecerdasan buatan
(AI) dan pemrosesan bahasa alami (NLU) untuk SISTADIM.

Modul di dalamnya terbagi menjadi dua lapisan besar:

1. Lapisan AI lama / deterministik:
   - `command_interpreter.py`
   - `gemini_client.py`
   - `intent_parser.py`
   - `intent_pattern_resolver.py`
   - `response_validator.py`
   - `trainer.py`

2. Lapisan NLU berlapis (L1–L4) di subdirektori `nlu/`:
   - `normalizer.py`      (L1)
   - `fuzzy.py`           (L2b)
   - `lexicon.py`         (kamus)
   - `multi_intent.py`
   - `gemini_nlu.py`      (L4)
   - `slot_filler.py`     (L3)
   - `pipeline.py`        (orkestrator)
   - `metrics.py`         (observability)

Seluruh modul AI hanya bertugas MEMAHAMI teks. Tidak ada eksekusi
transaksi, tidak ada penulisan ke database, dan tidak ada pemanggilan
langsung ke Google Sheets.

================================================================
STRUKTUR DIREKTORI
================================================================

src/ai/
├── __init__.py
├── command_interpreter.py
├── gemini_client.py
├── intent_parser.py
├── intent_pattern_resolver.py
├── response_validator.py
├── trainer.py
└── nlu/
    ├── __init__.py
    ├── fuzzy.py
    ├── gemini_nlu.py
    ├── lexicon.py
    ├── metrics.py
    ├── multi_intent.py
    ├── normalizer.py
    ├── pipeline.py
    ├── slot_filler.py
    └── README.md

================================================================
DETAIL FILE
================================================================

----------------------------------------------------------------
FILE: src/ai/__init__.py
----------------------------------------------------------------
FUNGSI:
  - Penanda paket `src.ai`.
  - Mengekspor simbol publik dari modul AI lama:
      GeminiClient, GeminiError, IntentParser, CommandInterpreter,
      AIResponseValidationError, validate_ai_result.

----------------------------------------------------------------
FILE: src/ai/command_interpreter.py
----------------------------------------------------------------
FUNGSI:
  - Menerjemahkan hasil parsing intent menjadi objek `WhatsAppCommand`
    yang dapat dieksekusi oleh command handler.

KELAS:
  - CommandInterpreter
      Method:
        interpret(result: dict) -> WhatsAppCommand
          - Memvalidasi hasil AI via `validate_ai_result`.
          - Mengambil intent dan memetakannya ke command.
          - Menolak intent `unknown`, `clarification`, `greeting`.
          - Mengembalikan `WhatsAppCommand` berisi command, parameter,
            parameter_type, entity, record_id, data.

CATATAN:
  - Modul ini tidak mengeksekusi perintah apa pun.
  - Hanya bertugas menjembatani output AI ke command parser.

----------------------------------------------------------------
FILE: src/ai/gemini_client.py
----------------------------------------------------------------
FUNGSI:
  - Klien HTTP REST untuk Gemini API.
  - Digunakan oleh `IntentParser` dan `NLUPipeline` (L4).

KELAS:
  - GeminiClient
      Constructor:
        GeminiClient(api_key=None, model=None, timeout=None)
      Method:
        generate_text(prompt) -> str
        generate_json(prompt) -> dict

  - GeminiError (RuntimeError)

KONFIGURASI:
  - API key dikirim via header `x-goog-api-key`, bukan query string.
  - Model default: `gemini-2.0-flash`.
  - Timeout default: 30 detik.
  - Retry eksponensial untuk HTTP 429/5xx (maks 3 percobaan).
  - Meminta output JSON via `responseMimeType`.

CATATAN:
  - Klien ini sinkron (urllib). Pemanggil dari FastAPI harus
    menjalankan di threadpool atau memakai varian async di
    `GeminiNLU.resolve_async`.

----------------------------------------------------------------
FILE: src/ai/intent_parser.py
----------------------------------------------------------------
FUNGSI:
  - Parser intent hybrid: deterministik (regex) + AI (Gemini).
  - Menghasilkan dict intent, parameter, parameter_type, confidence,
    dan filters.

KELAS:
  - IntentParser
      Constructor:
        IntentParser(client: GeminiClient | None = None)
      Method:
        parse(text, context=None) -> dict

FUNGSI INTERNAL:
  - _detect_intent_deterministic(text)
  - _extract_period(low)
  - _extract_filters(low)
  - _sanitize_filters(value)

CATATAN:
  - Deteksi deterministik selalu dijalankan lebih dulu.
  - AI (Gemini) hanya dipanggil sebagai fallback.
  - Filter yang dikenal: nama_customer, agen, sub_agent, sheet,
    product_id, produk, mobil, supir, shift, mesin, status,
    ambil_kirim, invoice_id.

----------------------------------------------------------------
FILE: src/ai/intent_pattern_resolver.py
----------------------------------------------------------------
FUNGSI:
  - Resolver pola perintah dari worksheet `dB_intent_pattern`.
  - Menyediakan pencocokan phrase → intent secara deterministik.

KELAS:
  - IntentPatternResolver
      Constructor:
        IntentPatternResolver(repository=None)
      Method:
        resolve(text) -> dict | None
        record_command(phrase, intent, operation, entity, action,
                       confidence, operation_source) -> dict | None

FUNGSI INTERNAL:
  - _normalize(value)
  - _load()
  - _infer_metadata(intent, phrase)
  - _extract_parameter(text)

KONSTANTA:
  - FIELDS = (frequency, is_correct, updated_at, created_at,
              intent, phrase)
  - OPERATIONS = {CREATE, READ, UPDATE, DELETE}

CATATAN:
  - Schema live tidak memiliki kolom operation/entity/action.
  - Metadata operasi diinfer dari intent + phrase.
  - `record_command` menyimpan pola baru ke dB_intent_pattern.

----------------------------------------------------------------
FILE: src/ai/response_validator.py
----------------------------------------------------------------
FUNGSI:
  - Validator output AI agar hanya intent yang diizinkan yang
    dapat diproses lebih lanjut.

FUNGSI:
  - validate_ai_result(result) -> dict

KONSTANTA:
  - ALLOWED_INTENTS: mapping intent yang diizinkan.

KELAS:
  - AIResponseValidationError(ValueError)

ATURAN:
  - Output harus dict.
  - Intent harus salah satu dari ALLOWED_INTENTS.
  - Parameter tanggal harus DD-MM-YYYY jika parameter_type = "date".
  - parameter_type hanya boleh: None, today, date, name, month, year.

----------------------------------------------------------------
FILE: src/ai/trainer.py
----------------------------------------------------------------
FUNGSI:
  - Pelatih pola intent dari percakapan (deprecated untuk runtime).
  - Menyimpan dan memuat pola dari `dB_intent_pattern`.

KELAS:
  - IntentTrainer
      Constructor:
        IntentTrainer()
      Method:
        learn(user_input, predicted_intent, is_correct=True)
        predict(user_input) -> str | None

FUNGSI INTERNAL:
  - _load_patterns()
  - _save_pattern(phrase, intent, is_correct)
  - _update_pattern(phrase, intent, increment=True)

CATATAN:
  - `learn()` sekarang tidak menulis ke database (deprecated).
  - Pola dikurasi manual di Google Sheets.
  - `predict()` mencocokkan exact match atau overlap kata.

================================================================
SUBDIREKTORI: src/ai/nlu
================================================================

----------------------------------------------------------------
FILE: src/ai/nlu/__init__.py
----------------------------------------------------------------
FUNGSI:
  - Mengekspor seluruh komponen NLU berlapis.

EKSPOR:
  Normalizer, NormalizedText, FuzzyMatcher, FuzzyMatch,
  SlotFiller, NLUSlots, split_multi_intent, GeminiNLU,
  GeminiNLUResult, nlu_metrics, NLUMetrics, NLUPipeline, NLUResult.

----------------------------------------------------------------
FILE: src/ai/nlu/lexicon.py
----------------------------------------------------------------
FUNGSI:
  - Kamus dan knowledge base murni untuk NLU.
  - Tidak ada logic eksekusi dan tidak ada I/O.

KONSTANTA:
  - ABBREVIATIONS: singkatan umum WhatsApp Indonesia.
  - NUMBER_WORDS: angka informal (kata → angka).
  - SUFFIX_MULTIPLIER: sufiks angka (rb, jt, dll).
  - RELATIVE_DATES: frasa tanggal relatif.
  - GREETING_PREFIXES: sapaan yang dibuang dari awal kalimat.
  - POLITE_PHRASES: frasa sopan yang dibuang.
  - INTENT_KEYWORDS: kata kunci per intent untuk fuzzy matching.
  - GREETING_WORDS: kata sapaan.
  - QUERY_KEYWORDS: kata kunci pertanyaan.

----------------------------------------------------------------
FILE: src/ai/nlu/normalizer.py
----------------------------------------------------------------
FUNGSI:
  - L1 — Normalizer bahasa Indonesia untuk chat WhatsApp.
  - Mengubah variasi tulisan user menjadi bentuk kanonik.

KELAS:
  - Normalizer
      Method:
        normalize(text) -> NormalizedText
        parse_date(text, today=None) -> date | None
        preset_to_range(preset, today=None) -> tuple[date, date] | None

DATACLASS:
  - NormalizedText
      Atribut: raw, normalized, tokens, numerals, date_preset,
               date_offsets, greeting_stripped, is_greeting_only,
               has_polite_marker, notes.

FUNGSI INTERNAL:
  - _strip_noise_emoji(text)
  - _strip_greeting(tokens)
  - _extract_number_units(text)
  - _extract_number_words(tokens)
  - _detect_date_preset(text)
  - _detect_relative_days(text)

----------------------------------------------------------------
FILE: src/ai/nlu/fuzzy.py
----------------------------------------------------------------
FUNGSI:
  - L2 — Fuzzy matching untuk toleransi typo & sinonim.
  - Implementasi Levenshtein distance tanpa dependensi eksternal.

KELAS:
  - FuzzyMatcher
      Constructor:
        FuzzyMatcher(keyword_map=None, threshold=0.78, max_distance=3)
      Method:
        match_token(token) -> (intent, matched_keyword, score) | None
        match_tokens(tokens) -> dict[intent, FuzzyMatch]
        best_intent(tokens) -> (intent, score) | None

DATACLASS:
  - FuzzyMatch
      Atribut: intent, user_token, matched_keyword, distance, score.

FUNGSI:
  - levenshtein(a, b, max_distance=4) -> int
  - similarity(a, b) -> float

----------------------------------------------------------------
FILE: src/ai/nlu/slot_filler.py
----------------------------------------------------------------
FUNGSI:
  - L3 — Slot filling untuk NLU.
  - Mengekstrak slot dari teks dan melengkapi dari konteks.

KELAS:
  - SlotFiller
      Constructor:
        SlotFiller(normalizer=None, known_sheets=None,
                   known_products=None)
      Method:
        fill(text, context=None, intent_hint=None) -> NLUSlots

DATACLASS:
  - NLUSlots
      Atribut: intent, entity, date, date_preset, sheet, product,
               vehicle, shift, status, parameter_type, missing, notes.

FUNGSI INTERNAL:
  - _fill_date, _fill_sheet, _fill_product, _fill_vehicle,
    _fill_shift, _fill_status, _fill_parameter_type,
    _fill_from_context, _mark_missing.

----------------------------------------------------------------
FILE: src/ai/nlu/multi_intent.py
----------------------------------------------------------------
FUNGSI:
  - Splitter multi-intent untuk kalimat gabungan bahasa Indonesia.

FUNGSI:
  - split_multi_intent(text, min_part_len=6, max_parts=4) -> list[str]

ATURAN:
  - Memisahkan berdasarkan "dan", "serta", "lalu", "kemudian",
    "terus", koma, titik koma, "+", "&".
  - Jika tidak yakin, kembalikan [text] (tidak di-split).

----------------------------------------------------------------
FILE: src/ai/nlu/gemini_nlu.py
----------------------------------------------------------------
FUNGSI:
  - L4 — Gemini structured NLU sebagai last resort.
  - Dipanggil hanya jika L1–L3 gagal.

KELAS:
  - GeminiNLU
      Constructor:
        GeminiNLU(client=None, known_sheets=None,
                  known_products=None, enabled=None)
      Method:
        available() -> bool
        update_catalog(known_sheets=None, known_products=None)
        resolve(text, context=None) -> GeminiNLUResult | None
        resolve_async(text, context=None) -> GeminiNLUResult | None

DATACLASS:
  - GeminiNLUResult
      Atribut: intent, entity, date, date_preset, sheet, product,
               vehicle, shift, confidence, reason, cached.

KONSTANTA:
  - _ALLOWED_INTENTS
  - _ALLOWED_ENTITIES
  - _ALLOWED_PRESETS
  - _ALLOWED_SHIFTS
  - _SCHEMA
  - _MIN_CONFIDENCE = 0.70
  - _CACHE_TTL_SECONDS = 3600

CATATAN:
  - Menggunakan cache Redis (async/sync).
  - Validasi slot sheet/produk terhadap whitelist.
  - Output Gemini divalidasi ketat; confidence < 0.70 dianggap None.

----------------------------------------------------------------
FILE: src/ai/nlu/metrics.py
----------------------------------------------------------------
FUNGSI:
  - Observability untuk NLU SISTADIM.
  - Thread-safe, in-memory.

KELAS:
  - NLUMetrics
      Method:
        record_resolution(layer, intent, confidence, latency_ms, raw_text)
        record_gemini_call(latency_ms, cache_hit)
        snapshot() -> dict
        reset()

VARIABEL:
  - nlu_metrics = NLUMetrics

METRIK:
  - total, resolved, unknown, resolution_rate
  - by_layer
  - unknown_top_phrases
  - intent_top
  - confidence
  - gemini: calls, cache_hits, cache_misses, cache_hit_ratio,
            latency_ms
  - latency_ms_per_layer
  - generated_at

----------------------------------------------------------------
FILE: src/ai/nlu/pipeline.py
----------------------------------------------------------------
FUNGSI:
  - Orkestrator NLU SISTADIM (L1–L4).
  - Facade tunggal untuk memproses teks.

KELAS:
  - NLUPipeline
      Constructor:
        NLUPipeline(normalizer=None, fuzzy=None, slot_filler=None,
                    gemini=None, pattern_matcher=None,
                    sheet_provider=None, product_provider=None,
                    enable_gemini=True, gemini_min_confidence=0.70)
      Method:
        resolve(text, context=None) -> NLUResult
        resolve_async(text, context=None) -> NLUResult

DATACLASS:
  - NLUResult
      Atribut: layer, intent, entity, slots, confidence,
               normalized, raw_text, parts, notes, gemini_reason.
      Method: to_dict()

ALUR:
  1. L1 Normalizer
  2. L2a Pattern resolver (jika pattern_matcher disediakan)
  3. L2b Fuzzy
  4. L3 Slot filler (dari context)
  5. L4 Gemini (last resort)

CATATAN:
  - `resolve_async` wajib dipakai dari route FastAPI untuk
    menghindari blocking event loop.

----------------------------------------------------------------
FILE: src/ai/nlu/README.md
----------------------------------------------------------------
FUNGSI:
  - Dokumentasi internal untuk subpaket NLU.
  - (Isi file tidak disertakan dalam cuplikan kode, tetapi
     keberadaannya tercatat di struktur proyek.)

================================================================
CATATAN UMUM
================================================================

1. Seluruh modul AI hanya bertugas memahami teks.
2. Tidak ada eksekusi transaksi di lapisan ini.
3. Tidak ada penulisan ke database atau Google Sheets.
4. Modul NLU berlapis (L1–L4) bersifat additive dan tidak
   mengubah intent parser lama.
5. Integrasi ke handler bersifat opsional.
6. Gemini hanya dipanggil sebagai last resort dan divalidasi ketat.
7. Metrics NLU diekspos melalui endpoint `/nlu/metrics`.

================================================================
SELESAI
================================================================