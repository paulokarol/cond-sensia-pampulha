"""Testa as telas Streamlit com serviços externos simulados."""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend import Supabase, ServiceError  # noqa: E402


def fake_create(_self, payload):
    return dict(
        payload, created_at="2026-12-23T15:00:00Z", updated_at="2026-12-23T15:00:00Z",
        status="Aberto", responsavel="", observacao_interna="", email_status="pendente",
        email_message_id=None, email_enviado_em=None,
    )


class AppTests(unittest.TestCase):
    def make_app(self):
        app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=15)
        app.secrets.update({
            "SUPABASE_URL": "https://example.supabase.co",
            "SUPABASE_SECRET_KEY": "sb_secret_fake",
            "SUPABASE_PUBLISHABLE_KEY": "sb_publishable_fake",
            "ADMIN_USER_ID": str(uuid4()),
        })
        return app.run()

    def fill(self, app):
        for key, value in {
            "name": "Morador Teste", "tower": "A", "unit": "101",
            "email": "morador@example.com", "subject": "Luz apagada",
        }.items():
            app.text_input(key=f"public_0_{key}").set_value(value)
        app.selectbox(key="public_0_category").select_index(0)
        app.text_area(key="public_0_description").set_value("A luminária da garagem não está funcionando.")
        app.checkbox(key="public_0_consent").check()

    def test_public_form_and_receipt(self):
        app = self.make_app()
        self.assertFalse(app.exception)
        app.button[0].click().run()
        self.assertTrue(app.error)
        self.fill(app)
        with patch.object(Supabase, "create_ticket", fake_create):
            app.button[0].click().run()
        self.assertFalse(app.exception)
        self.assertTrue(any("registrado com sucesso" in item.value for item in app.success))
        self.assertEqual(app.session_state["receipt"]["email_status"], "pendente")

    def test_store_failure_retries_same_id(self):
        app = self.make_app()
        self.fill(app)
        with patch.object(Supabase, "create_ticket", side_effect=ServiceError("Supabase")):
            app.button[0].click().run()
        self.assertFalse(app.exception)
        ticket_id = app.session_state["pending_ticket"]["id"]
        with patch.object(Supabase, "create_ticket", fake_create):
            app.button[0].click().run()
        self.assertEqual(app.session_state["receipt"]["id"], ticket_id)

    def test_admin_requires_login_and_supports_dashboard(self):
        app = self.make_app()
        with patch.object(Supabase, "list_tickets") as list_tickets:
            app.radio[0].set_value("Administração").run()
            list_tickets.assert_not_called()
        self.assertFalse(app.exception)
        self.assertEqual(app.text_input[1].label, "Senha")
        row = fake_create(None, {
            "id": str(uuid4()), "nome": "Morador Teste",
            "torre": "A", "unidade": "101", "email": "morador@example.com",
            "assunto": "Luz apagada", "descricao": "A luminária da garagem não funciona.",
            "categoria": "Manutenção e infraestrutura", "prioridade": "Normal",
        })
        with patch.object(Supabase, "sign_in", return_value={"token": "fake", "expires_at": 9999999999}), \
             patch.object(Supabase, "is_admin", return_value=True), \
             patch.object(Supabase, "list_tickets", return_value=[row]), \
             patch.object(Supabase, "update_ticket", return_value=row) as update:
            app.text_input[0].set_value("admin@example.com")
            app.text_input[1].set_value("fake")
            app.button[0].click().run()
            self.assertFalse(app.exception)
            self.assertEqual(len(app.dataframe), 1)
            next(button for button in app.button if button.label == "Salvar atualização").click().run()
            update.assert_called_once()
            self.assertFalse(app.exception)


if __name__ == "__main__":
    unittest.main()
