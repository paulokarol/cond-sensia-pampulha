"""Regras de negócio e integração HTTPS (biblioteca padrão do Python).

Sem dependência do SDK do Supabase: a comunicação usa a Data API (PostgREST)
e o Supabase Auth. Nunca importe os segredos no navegador.
"""
import json
import logging
import re
import time
from dataclasses import dataclass
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, build_opener, HTTPRedirectHandler
from uuid import UUID, uuid4

LOGGER = logging.getLogger("sensia")
CATEGORIES = (
    "Manutenção e infraestrutura", "Segurança e acessos", "Limpeza e conservação",
    "Áreas comuns e convivência", "Financeiro e cobrança",
    "Administração e documentação", "Sugestões e melhorias", "Outros",
)
PRIORITIES = ("Normal", "Alta")
STATUSES = ("Aberto", "Em análise", "Em atendimento", "Concluído", "Encerrado")
EMAIL_STATES = ("pendente", "enviado", "falha")
TICKET_FIELDS = (
    "id", "created_at", "updated_at", "nome", "torre", "unidade", "email",
    "categoria", "prioridade", "assunto", "descricao", "status",
    "responsavel", "observacao_interna", "email_status", "email_message_id",
    "email_enviado_em",
)
EMAIL_RE = re.compile(r"[^\s<>@]+@[^\s<>@]+\.[^\s<>@]+\Z")


class ServiceError(Exception):
    """Falha externa: não expõe respostas de APIs, chaves nem dados pessoais."""

    def __init__(self, service, status=None):
        self.service = service
        self.status = status
        super().__init__(f"{service}: operação indisponível ({status or 'conexão'}).")


class ValidationError(ValueError):
    pass


class NoRedirect(HTTPRedirectHandler):
    """Não encaminhar credenciais para um destino HTTP redirecionado."""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def http_json(service, url, method="GET", headers=None, data=None, timeout=15):
    payload = None if data is None else json.dumps(data, ensure_ascii=False).encode("utf-8")
    request_headers = {
        "Accept": "application/json", "Content-Type": "application/json",
        "User-Agent": "sensia-pampulha/1.0",
    }
    request_headers.update(headers or {})
    req = Request(url, data=payload, headers=request_headers, method=method)
    try:
        with build_opener(NoRedirect()).open(req, timeout=timeout) as response:
            raw = response.read()
            return json.loads(raw) if raw else None
    except HTTPError as error:
        LOGGER.warning("%s: HTTP %s", service, error.code)
        raise ServiceError(service, error.code) from None
    except (URLError, TimeoutError, OSError, ValueError):
        LOGGER.warning("%s: falha de comunicação", service)
        raise ServiceError(service) from None


@dataclass(frozen=True)
class Settings:
    supabase_url: str
    supabase_secret_key: str
    supabase_publishable_key: str = ""
    admin_user_id: str = ""
    resend_api_key: str = ""
    email_from: str = ""
    email_to: str = "paulo.tq82@gmail.com"

    def __post_init__(self):
        url = urlsplit(self.supabase_url)
        if (url.scheme != "https" or not url.hostname or url.username or url.password
                or url.query or url.fragment or url.path not in ("", "/")):
            raise ValidationError("Informe a URL HTTPS base do projeto Supabase.")
        if not self.supabase_secret_key or self.supabase_secret_key.startswith("sb_publishable_"):
            raise ValidationError("Configure a chave secreta de servidor do Supabase.")

    @property
    def admin_ready(self):
        try:
            UUID(self.admin_user_id)
        except (ValueError, TypeError):
            return False
        return bool(self.supabase_publishable_key)

    @property
    def email_ready(self):
        return bool(self.resend_api_key and self.email_from and EMAIL_RE.fullmatch(self.email_to))


def clean_text(value, label, min_length, max_length):
    result = str(value or "").strip()
    if not min_length <= len(result) <= max_length:
        raise ValidationError(f"{label}: informe entre {min_length} e {max_length} caracteres.")
    if "\x00" in result:
        raise ValidationError(f"{label}: contém um caractere inválido.")
    return result


def new_ticket(form, ticket_id=None):
    """Valida no servidor e só aceita campos pertencentes ao formulário público."""
    if form.get("consentimento") is not True:
        raise ValidationError("Confirme a ciência sobre o uso dos dados para registrar o chamado.")
    email = clean_text(form.get("email"), "E-mail", 5, 254)
    if not EMAIL_RE.fullmatch(email):
        raise ValidationError("Informe um e-mail de contato válido.")
    category = form.get("categoria")
    priority = form.get("prioridade")
    if category not in CATEGORIES or priority not in PRIORITIES:
        raise ValidationError("Selecione uma categoria e uma prioridade válidas.")
    return {
        "id": str(UUID(str(ticket_id))) if ticket_id else str(uuid4()),
        "nome": clean_text(form.get("nome"), "Nome", 3, 120),
        "torre": clean_text(form.get("torre"), "Torre/bloco", 1, 40),
        "unidade": clean_text(form.get("unidade"), "Unidade", 1, 30),
        "email": email,
        "categoria": category,
        "prioridade": priority,
        "assunto": clean_text(form.get("assunto"), "Assunto", 5, 120),
        "descricao": clean_text(form.get("descricao"), "Descrição", 10, 3000),
    }


def protocol(ticket_id):
    return "SP-" + str(UUID(str(ticket_id))).upper()


def parse_protocol(value):
    value = str(value).strip()
    if value.upper().startswith("SP-"):
        value = value[3:]
    try:
        return str(UUID(value))
    except (ValueError, TypeError):
        raise ValidationError("Protocolo inválido. Cole o código completo recebido na abertura.") from None


class Supabase:
    def __init__(self, settings):
        self.settings = settings
        self.base = settings.supabase_url.rstrip("/")

    def _headers(self, key, token=None):
        headers = {"apikey": key}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        elif key.startswith("eyJ"):  # chaves JWT legadas (anon / service_role)
            headers["Authorization"] = f"Bearer {key}"
        return headers

    def _rest(self, method="GET", params=None, data=None, prefer=None):
        headers = self._headers(self.settings.supabase_secret_key)
        if prefer:
            headers["Prefer"] = prefer
        query = "?" + urlencode(params) if params else ""
        return http_json(
            "Supabase", self.base + "/rest/v1/chamados" + query,
            method, headers, data,
        )

    def get_ticket(self, ticket_id):
        rows = self._rest(params={"id": "eq." + str(UUID(str(ticket_id))), "select": "*", "limit": 1})
        return rows[0] if rows else None

    def create_ticket(self, payload):
        # A chave primária é gerada antes da requisição. Repetir a mesma tentativa
        # não gera novo chamado mesmo se a primeira resposta se perder.
        rows = self._rest(
            "POST", {"on_conflict": "id"}, payload,
            "resolution=ignore-duplicates,return=representation",
        )
        ticket = rows[0] if rows else self.get_ticket(payload["id"])
        if not ticket or any(ticket.get(k) != v for k, v in payload.items()):
            raise ServiceError("Supabase")
        return ticket

    def list_tickets(self, status=None, category=None, priority=None,
                     notification=None, ticket_id=None, offset=0, limit=50):
        params = {
            "select": ",".join(TICKET_FIELDS), "order": "created_at.desc,id.desc",
            "limit": min(max(int(limit), 1), 100), "offset": max(int(offset), 0),
        }
        for key, value in (
            ("status", status), ("categoria", category), ("prioridade", priority),
            ("email_status", notification),
        ):
            if value:
                params[key] = "eq." + value
        if ticket_id:
            params["id"] = "eq." + str(UUID(str(ticket_id)))
        return self._rest(params=params) or []

    def update_ticket(self, ticket_id, status, responsible, notes):
        if status not in STATUSES:
            raise ValidationError("Status inválido.")
        data = {
            "status": status,
            "responsavel": clean_text(responsible, "Responsável", 0, 120),
            "observacao_interna": clean_text(notes, "Observação interna", 0, 3000),
        }
        rows = self._rest("PATCH", {"id": "eq." + str(UUID(str(ticket_id)))}, data, "return=representation")
        if not rows:
            raise ServiceError("Supabase")
        return rows[0]

    def set_notification(self, ticket_id, state, message_id=None, sent_at=None):
        if state not in EMAIL_STATES:
            raise ValidationError("Estado de notificação inválido.")
        params = {"id": "eq." + str(UUID(str(ticket_id))), "email_status": "neq.enviado"}
        data = {"email_status": state, "email_message_id": message_id, "email_enviado_em": sent_at}
        return self._rest("PATCH", params, data, "return=representation")

    def sign_in(self, email, password):
        if not self.settings.admin_ready:
            raise ValidationError("Área restrita ainda não configurada.")
        result = http_json(
            "Supabase Auth", self.base + "/auth/v1/token?grant_type=password", "POST",
            self._headers(self.settings.supabase_publishable_key),
            {"email": email.strip(), "password": password},
        )
        user = (result or {}).get("user") or {}
        if user.get("id") != self.settings.admin_user_id or not result.get("access_token"):
            raise ServiceError("Supabase Auth", 403)
        return {
            "token": result["access_token"],
            "expires_at": min(
                time.time() + int(result.get("expires_in", 3600)), time.time() + 3600
            ),
        }

    def is_admin(self, session):
        if not session or not self.settings.admin_ready or time.time() >= session.get("expires_at", 0):
            return False
        user = http_json(
            "Supabase Auth", self.base + "/auth/v1/user",
            headers=self._headers(self.settings.supabase_publishable_key, session["token"]),
        )
        return bool(user and user.get("id") == self.settings.admin_user_id)

    def sign_out(self, session):
        if session and session.get("token"):
            http_json(
                "Supabase Auth", self.base + "/auth/v1/logout?scope=local", "POST",
                self._headers(self.settings.supabase_publishable_key, session["token"]),
            )


def notification_message(ticket):
    """Cópia textual da abertura, sem HTML nem conteúdo executável."""
    return (
        f"SENSIA PAMPULHA — NOVO CHAMADO\n\n"
        f"Protocolo: {protocol(ticket['id'])}\n"
        f"Registrado em: {ticket['created_at']} (ISO 8601)\n"
        f"Morador: {ticket['nome']}\n"
        f"Torre/bloco: {ticket['torre']} | Unidade: {ticket['unidade']}\n"
        f"E-mail de contato: {ticket['email']}\n"
        f"Categoria: {ticket['categoria']}\n"
        f"Prioridade solicitada: {ticket['prioridade']}\n"
        f"Assunto: {ticket['assunto']}\n\n"
        f"Relato:\n{ticket['descricao']}\n\n"
        "Registro disponível no painel restrito do condomínio.\n"
        "Mensagem destinada à administração; preserve os dados do morador."
    )


def send_notification(db, ticket, settings):
    """Retorna enviado, falha ou pendente. Enviado = aceito pelo provedor."""
    from datetime import datetime, timezone

    if ticket.get("email_status") == "enviado":
        return "enviado"
    if not settings.email_ready:
        return "pendente"
    try:
        result = http_json(
            "Resend", "https://api.resend.com/emails", "POST",
            {
                "Authorization": f"Bearer {settings.resend_api_key}",
                "Idempotency-Key": f"sensia-chamado/{ticket['id']}",
            },
            {
                "from": settings.email_from, "to": [settings.email_to],
                "subject": f"[Sensia Pampulha] Novo chamado {protocol(ticket['id'])}",
                "text": notification_message(ticket),
            },
        )
        message_id = (result or {}).get("id")
        if not message_id:
            raise ServiceError("Resend")
    except ServiceError:
        try:
            db.set_notification(ticket["id"], "falha")
        except ServiceError:
            pass
        return "falha"

    try:
        db.set_notification(
            ticket["id"], "enviado", message_id,
            datetime.now(timezone.utc).isoformat(),
        )
    except ServiceError:
        # A API aceitou o e-mail, mas a atualização do banco pode ter falhado.
        # Mantém a chave de idempotência em eventuais novas tentativas.
        return "pendente"
    return "enviado"
