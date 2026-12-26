# /home/nitesane98/Documents/Sistadim-ERP/src/ai/trainer.py

from __future__ import annotations

import json
from collections import defaultdict
from datetime import datetime
from typing import Any, Dict, List, Optional

from src.database.repository import GoogleSheetsRepository
from src.config.constants import WORKSHEETS


class IntentTrainer:
    """
    Melatih chatbot dari percakapan: menyimpan pola kata → intent,
    dan memperbarui daftar alias/intent secara dinamis.
    Data training disimpan di Google Sheets (dB_intent_pattern).
    """

    def __init__(self):
        self.repo = GoogleSheetsRepository(WORKSHEETS["intent_pattern"])
        self._patterns: Dict[str, str] = {}
        self._load_patterns()

    def _load_patterns(self) -> None:
        """Muat semua pola intent dari database."""
        try:
            records = self.repo.all()
            for record in records:
                phrase = record.get("phrase", "").strip().lower()
                intent = record.get("intent", "").strip()
                if phrase and intent:
                    self._patterns[phrase] = intent
        except Exception:
            pass

    def learn(self, user_input: str, predicted_intent: str, is_correct: bool = True) -> None:
        return

    def predict(self, user_input: str) -> Optional[str]:
        """Cocokkan input dengan pola yang diketahui."""
        phrase = user_input.strip().lower()
        # Cocokkan exact match
        if phrase in self._patterns:
            return self._patterns[phrase]

        words = set(phrase.split())
        best_match = None
        best_score = 0
        for pattern, intent in self._patterns.items():
            pattern_words = set(pattern.split())
            overlap = len(words & pattern_words)
            if overlap > best_score:
                best_score = overlap
                best_match = intent
        if best_score >= 2:  # minimal 2 kata cocok
            return best_match

        return None

    def _save_pattern(self, phrase: str, intent: str, is_correct: bool) -> None:
        """Simpan pola baru ke Google Sheets."""
        try:
            self.repo.insert({
                "phrase": phrase,
                "intent": intent,
                "created_at": datetime.now().isoformat(),
                "updated_at": datetime.now().isoformat(),
                "is_correct": "true" if is_correct else "false",
                "frequency": "1"
            })
        except Exception:
            pass

    def _update_pattern(self, phrase: str, intent: str, increment: bool = True) -> None:
        """Perbarui frekuensi pola yang sudah ada."""
        records = self.repo.all()
        for idx, record in enumerate(records, start=2):
            if record.get("phrase") == phrase and record.get("intent") == intent:
                freq = int(record.get("frequency", "0")) + 1
                try:
                    self.repo.update_by_id("phrase", phrase, {
                        "frequency": str(freq),
                        "updated_at": datetime.now().isoformat()
                    })
                    self._load_patterns()  # reload cache
                except Exception:
                    pass
                return