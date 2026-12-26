from types import SimpleNamespace
import unittest
from unittest.mock import patch

from src.ai.nlg.generator import NLGContext, NLGGenerator
from src.whatsapp.command_handler import WhatsAppCommandHandler


class FakeClient:
    def __init__(self, response: str):
        self.response = response
        self.last_prompt = ""

    def generate_text(self, prompt: str) -> str:
        self.last_prompt = prompt
        return self.response


class FakeInjectedContext:
    def to_prompt_block(self) -> str:
        return "Konteks pengujian: hanya gunakan informasi yang tersedia."


class FakeContextInjector:
    def build(self, **_kwargs):
        return FakeInjectedContext()


class NLGGeneratorTests(unittest.TestCase):
    def test_unknown_template_returns_nonempty_fallback(self):
        generator = NLGGenerator(context_injector=False)

        result = generator.generate("template_yang_tidak_ada")

        self.assertEqual(result.layer, "fallback")
        self.assertTrue(result.text.strip())

    def test_rephrase_prompt_includes_injected_context(self):
        client = FakeClient("✅ Pesan berhasil.")
        generator = NLGGenerator(
            claude_client=client,
            context_injector=FakeContextInjector(),
        )

        result = generator._try_claude_rephrase(
            "status_ok",
            "Berhasil.",
            NLGContext(user_id="user-test", intent="status_ok"),
        )

        self.assertEqual(result, "✅ Pesan berhasil.")
        self.assertIn("Konteks pengujian", client.last_prompt)
        self.assertIn("Berhasil.", client.last_prompt)

    def test_assistant_reply_is_limited_to_400_characters(self):
        client = FakeClient("A" * 600)
        generator = NLGGenerator(claude_client=client, context_injector=False)

        with patch(
            "src.config.settings.settings",
            SimpleNamespace(claude_assistant_reply_max_chars=600),
        ):
            result = generator.assistant_reply("Tolong bantu")

        self.assertEqual(len(result.text), 400)
        self.assertEqual(result.layer, "claude")

    def test_assistant_reply_respects_lower_configured_limit(self):
        client = FakeClient("A" * 400)
        generator = NLGGenerator(claude_client=client, context_injector=False)

        with patch(
            "src.config.settings.settings",
            SimpleNamespace(claude_assistant_reply_max_chars=250),
        ):
            result = generator.assistant_reply("Tolong bantu")

        self.assertEqual(len(result.text), 250)

    def test_claude_nlu_reply_is_limited_before_whatsapp_delivery(self):
        handler = object.__new__(WhatsAppCommandHandler)

        with patch(
            "src.config.settings.settings",
            SimpleNamespace(claude_assistant_reply_max_chars=600),
        ):
            result = handler._assistant_reply_result(
                "sender-test",
                "Pertanyaan bebas",
                reply_from_claude="B" * 600,
            )

        self.assertEqual(len(result["message"]), 400)

    def test_assistant_reply_includes_injected_context(self):
        client = FakeClient("Saya siap membantu.")
        generator = NLGGenerator(
            claude_client=client,
            context_injector=FakeContextInjector(),
        )

        result = generator.assistant_reply(
            "Apa yang bisa Anda lakukan?",
            context=NLGContext(user_id="user-test"),
            history=[{"role": "user", "text": "Halo"}],
        )

        self.assertEqual(result.text, "Saya siap membantu.")
        self.assertIn("Konteks pengujian", client.last_prompt)

    def test_rephrase_prompt_does_not_repeat_dynamic_context(self):
        client = FakeClient("Pesan berhasil.")
        generator = NLGGenerator(
            claude_client=client,
            context_injector=FakeContextInjector(),
        )

        generator._try_claude_rephrase(
            "status_ok",
            "Berhasil.",
            NLGContext(),
        )

        self.assertEqual(
            client.last_prompt.count("KONTEKS DINAMIS"),
            1,
        )


if __name__ == "__main__":
    unittest.main()