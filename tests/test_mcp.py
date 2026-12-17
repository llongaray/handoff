import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from aray_meeting import mcp_server
from aray_meeting.config import load_config
from aray_meeting.domain import TranscriptSegment
from aray_meeting.service import MeetingService


def call(name, **arguments):
    reply = mcp_server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                               "params": {"name": name, "arguments": arguments}})
    return reply["result"]["isError"], reply["result"]["content"][0]["text"]


class McpServerTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        patcher = patch.object(mcp_server, "ROOT", root)
        patcher.start()
        self.addCleanup(patcher.stop)
        service = MeetingService(root, load_config(root))
        meeting = service.start_meeting("Fixture MCP", "vexa", "synthetic")
        service.add_segment(TranscriptSegment(meeting.id, "teams", 1, 2, "senha: abc123 no SIGA", "Alfa"))
        service.store.save_integration(meeting.id, "vexa", "7", "teams", "n", "active")
        service.close()

    def test_content_requires_consent_and_is_sanitized(self):
        failed, text = call("consultar_discussao")
        self.assertTrue(failed)
        self.assertNotIn("SIGA", text)
        call("autorizar_analise_externa", autorizado_pelo_usuario=True)
        failed, text = call("consultar_discussao")
        self.assertFalse(failed)
        self.assertIn("SIGA", text)
        self.assertNotIn("abc123", text)

    def test_passive_is_default_and_other_modes_need_authorization(self):
        self.assertIn("Modo passivo", call("falar", texto="oi")[1])
        self.assertTrue(call("definir_modo", modo="interativo")[0])
        self.assertFalse(call("definir_modo", modo="assistido", autorizado_pelo_usuario=True)[0])
        self.assertIn("aprovação", call("falar", texto="oi")[1])
        with patch.object(mcp_server.voz, "publish") as publish:
            self.assertFalse(call("falar", texto="Olá.", aprovado_pelo_usuario=True)[0])
            self.assertTrue(call("falar", texto="Olá.", aprovado_pelo_usuario=True)[0])
        self.assertEqual(1, publish.call_count)

    def test_panel_shows_meeting_and_strips_control_characters(self):
        from aray_meeting import painel

        service = MeetingService(mcp_server.ROOT, load_config(mcp_server.ROOT))
        meeting = service.store.current_meeting()
        service.add_segment(TranscriptSegment(meeting.id, "teams", 3, 4, "alerta \x1b[2J fim", "Beta"))
        service.close()
        with patch.object(painel, "_online", return_value=False):
            screen = painel.render(mcp_server.ROOT)
            hidden = painel.render(mcp_server.ROOT, lines=0)
        self.assertIn("Fixture MCP", screen)
        self.assertRegex(screen, r"Modo\s+passivo")
        self.assertNotIn("\x1b", screen)
        self.assertNotIn("alerta", hidden)

    def test_panel_keys_toggle_speech_and_quit(self):
        from aray_meeting import painel

        pressed = iter(["f", "5"])
        with patch.object(painel, "_online", return_value=False), \
                patch.object(painel.sys.stdin, "isatty", return_value=True), \
                patch.object(painel.msvcrt, "kbhit", return_value=True), \
                patch.object(painel.msvcrt, "getwch", side_effect=lambda: next(pressed)):
            self.assertEqual(0, painel.run(mcp_server.ROOT))

    def test_interactive_reply_only_for_new_calls_from_others(self):
        from aray_meeting import painel

        call("definir_modo", modo="interativo", autorizado_pelo_usuario=True)
        call("autorizar_analise_externa", autorizado_pelo_usuario=True)
        auto = painel.AutoReply(mcp_server.ROOT)
        self.assertFalse(auto.pending())
        service = MeetingService(mcp_server.ROOT, load_config(mcp_server.ROOT))
        meeting = service.store.current_meeting()
        service.add_segment(TranscriptSegment(meeting.id, "teams", 5, 6, "Códex, qual o prazo?", "Beta"))
        service.close()
        self.assertFalse(auto.pending())  # espera a pessoa terminar a frase
        auto.changed_at -= 10
        self.assertTrue(auto.pending())
        service = MeetingService(mcp_server.ROOT, load_config(mcp_server.ROOT))
        service.add_segment(TranscriptSegment(meeting.id, "teams", 20, 21, "E quem fica responsável?", "Beta"))
        service.add_segment(TranscriptSegment(meeting.id, "teams", 22, 23, "Isso é com o Alfa mesmo.", "Gama"))
        service.close()
        self.assertFalse(auto.pending())  # continuação sem repetir o nome
        auto.changed_at -= 10
        self.assertTrue(auto.pending())
        self.assertEqual("Beta", auto.asker)

    def test_call_word_tolerates_transcription_errors(self):
        from aray_meeting.voz import called

        for text in ("responde córdex.", "Codex, e aí?", "codecs", "ô assistente", "cotes", "Call dex, ajuda",
                     "Chat, e o prazo?", "o bot sabe?", "pergunta pro GPT"):
            self.assertTrue(called(text), text)
        self.assertFalse(called("Vamos revisar o código das cores."))

    def test_join_without_authorization_is_refused(self):
        self.assertTrue(call("entrar_reuniao", url="https://teams.microsoft.com/meet/1")[0])
