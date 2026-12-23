import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend import (  # noqa: E402
    CATEGORIES, Settings, Supabase, ServiceError, ValidationError, new_ticket,
    protocol, parse_protocol, send_notification, notification_message,
)


def sample_form():
    return {
        "nome": "Morador de Teste", "torre": "A", "unidade": "101",
        "email": "morador@example.com", "categoria": CATEGORIES[0],
        "prioridade": "Normal", "assunto": "Iluminação da garagem",
        "descricao": "A luminária da garagem está apagada desde ontem.",
        "consentimento": True,
    }


class BackendTests(unittest.TestCase):
    def setUp(self):
        self.uid = str(uuid4())
        self.settings = Settings("https://example.supabase.co", "sb_secret_fake",
                                 "sb_publishable_fake", self.uid, "re_fake",
                                 "Teste <teste@example.com>")
        self.db = Supabase(self.settings)
        self.payload = new_ticket(sample_form())
        self.saved = dict(self.payload, created_at="2026-12-23T12:00:00+00:00",
                          email_status="pendente")

    def test_valid_ticket_restricts_fields_and_protocol(self):
        form = dict(sample_form(), status="Concluído", observacao_interna="injetado")
        result = new_ticket(form)
        self.assertNotIn("status", result)
        self.assertNotIn("observacao_interna", result)
        self.assertEqual(parse_protocol(protocol(result["id"])), result["id"])

    def test_invalid_inputs(self):
        for bad in ({"consentimento": False}, {"email": "inválido"},
                    {"categoria": "outra"}, {"descricao": "curto"},
                    {"prioridade": "urgência não prevista"}, {"nome": "  "},
                    {"unidade": "123\x00"}, {"assunto": "x" * 121}):
            with self.subTest(bad=bad), self.assertRaises(ValidationError):
                new_ticket(dict(sample_form(), **bad))
        with self.assertRaises(ValidationError):
            parse_protocol("SP-inválido")

    def test_settings_rejects_non_https(self):
        with self.assertRaises(ValidationError):
            Settings("http://example.com", "sb_secret_fake")

    def test_new_and_legacy_headers(self):
        self.assertEqual(self.db._headers("sb_secret_x"), {"apikey": "sb_secret_x"})
        self.assertEqual(self.db._headers("eyJfake")["Authorization"], "Bearer eyJfake")
        self.assertEqual(self.db._headers("sb_publishable_x", "user.jwt")["Authorization"], "Bearer user.jwt")

    @patch("backend.http_json")
    def test_insert_uses_upsert_ignore(self, request):
        request.return_value = [self.saved]
        self.assertEqual(self.db.create_ticket(self.payload), self.saved)
        args = request.call_args.args
        self.assertIn("on_conflict=id", args[1])
        self.assertEqual(args[2], "POST")
        self.assertIn("resolution=ignore-duplicates", args[3]["Prefer"])
        self.assertEqual(args[4]["id"], self.payload["id"])

    @patch("backend.http_json")
    def test_retry_recovers_existing_ticket(self, request):
        request.side_effect = [[], [self.saved]]
        self.assertEqual(self.db.create_ticket(self.payload), self.saved)
        self.assertEqual(request.call_count, 2)

    @patch("backend.http_json")
    def test_conflicting_retry_fails_closed(self, request):
        request.side_effect = [[], [dict(self.saved, assunto="Outro assunto")]]
        with self.assertRaises(ServiceError):
            self.db.create_ticket(self.payload)

    @patch("backend.http_json")
    def test_admin_allowlist(self, request):
        request.return_value = {"user": {"id": str(uuid4())}, "access_token": "t"}
        with self.assertRaises(ServiceError):
            self.db.sign_in("admin@example.com", "senha")
        request.return_value = {"user": {"id": self.uid}, "access_token": "t", "expires_in": 3600}
        session = self.db.sign_in("admin@example.com", "senha")
        request.return_value = {"id": self.uid}
        self.assertTrue(self.db.is_admin(session))
        request.return_value = {"id": str(uuid4())}
        self.assertFalse(self.db.is_admin(session))
        self.assertFalse(self.db.is_admin({"token": "x", "expires_at": 0}))

    @patch("backend.http_json")
    def test_send_includes_copy_and_recipient(self, request):
        request.return_value = {"id": "email-test"}
        db = Mock()
        result = send_notification(db, self.saved, self.settings)
        self.assertEqual(result, "enviado")
        args = request.call_args.args
        self.assertEqual(args[4]["to"], ["paulo.tq82@gmail.com"])
        self.assertIn(self.payload["descricao"], args[4]["text"])
        self.assertIn(self.payload["id"], args[3]["Idempotency-Key"])
        self.assertEqual(db.set_notification.call_args.args[:3],
                         (self.payload["id"], "enviado", "email-test"))

    @patch("backend.http_json", side_effect=ServiceError("Resend", 503))
    def test_email_failure_does_not_delete_ticket(self, request):
        db = Mock()
        self.assertEqual(send_notification(db, self.saved, self.settings), "falha")
        db.set_notification.assert_called_once_with(self.payload["id"], "falha")

    @patch("backend.http_json", return_value={"id": "email-test"})
    def test_email_state_update_failure(self, request):
        db = Mock()
        db.set_notification.side_effect = ServiceError("Supabase")
        self.assertEqual(send_notification(db, self.saved, self.settings), "pendente")

    @patch("backend.http_json")
    def test_already_sent_or_unconfigured_skips_network(self, request):
        db = Mock()
        self.assertEqual(send_notification(db, dict(self.saved, email_status="enviado"), self.settings), "enviado")
        empty = Settings("https://example.supabase.co", "sb_secret_fake")
        self.assertEqual(send_notification(db, self.saved, empty), "pendente")
        request.assert_not_called()

    def test_email_copy_does_not_include_internal_note(self):
        message = notification_message(dict(self.saved, observacao_interna="SEGREDO"))
        self.assertNotIn("SEGREDO", message)
        self.assertIn(self.payload["email"], message)


if __name__ == "__main__":
    unittest.main()
