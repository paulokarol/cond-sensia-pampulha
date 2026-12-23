"""Central de Chamados | Sensia Pampulha — aplicação Streamlit."""
import os
import time
from datetime import datetime, timedelta, timezone

import streamlit as st

from backend import (
    CATEGORIES, PRIORITIES, STATUSES, EMAIL_STATES, Settings, Supabase,
    ServiceError, ValidationError, new_ticket, parse_protocol, protocol,
    send_notification,
)

st.set_page_config(
    page_title="Sensia Pampulha | Central de Chamados", page_icon="🏢",
    layout="wide", initial_sidebar_state="collapsed",
)

# Apenas HTML estático: nenhum dado de moradores é interpolado neste bloco.
st.markdown(
    """
<style>
.block-container {max-width: 1120px; padding-top: 2.0rem; padding-bottom: 2rem;}
.sensia-hero {
  background: linear-gradient(120deg, #153d38, #255f51 72%, #487b64);
  color: #fff; padding: clamp(1.4rem, 4vw, 2.5rem);
  border-radius: 18px; margin-bottom: 1.4rem;
  box-shadow: 0 8px 24px rgba(19,61,55,.15);
}
.sensia-hero p {margin:0; line-height:1.5; color:#e4f5e9;}
.sensia-hero .eyebrow {font-size:.78rem; font-weight:700; letter-spacing:.14em;
  color:#d5e9df; text-transform:uppercase; margin-bottom:.5rem;}
.sensia-hero h1 {color:#fff; padding:0; margin:0 0 .45rem; font-size:clamp(1.7rem, 4vw, 2.6rem);}
[data-testid="stForm"] {border-radius:14px;}
[data-testid="stMetric"] {border:1px solid rgba(120,140,130,.2);
  border-radius:12px; padding:12px;}
</style>
<div class="sensia-hero">
  <p class="eyebrow">Condomínio Sensia Pampulha</p>
  <h1>Central de Chamados</h1>
  <p>Um canal organizado entre moradores, síndico e conselho.</p>
</div>
""",
    unsafe_allow_html=True,
)

# Preferir segredos do Streamlit; variáveis de ambiente são alternativa local.
def secret(name, default=""):
    try:
        value = st.secrets.get(name, os.environ.get(name, default))
    except (FileNotFoundError, KeyError):
        value = os.environ.get(name, default)
    return str(value or "").strip()


def get_settings():
    return Settings(
        supabase_url=secret("SUPABASE_URL"),
        supabase_secret_key=secret("SUPABASE_SECRET_KEY"),
        supabase_publishable_key=secret("SUPABASE_PUBLISHABLE_KEY"),
        admin_user_id=secret("ADMIN_USER_ID"),
        resend_api_key=secret("RESEND_API_KEY"),
        email_from=secret("EMAIL_FROM"),
        email_to=secret("EMAIL_TO", "paulo.tq82@gmail.com"),
    )


def format_date(value):
    if not value:
        return "—"
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        # Horário de Brasília (UTC−3) para o MVP.
        return dt.astimezone(timezone(timedelta(hours=-3))).strftime("%d/%m/%Y às %H:%M")
    except (ValueError, TypeError):
        return "—"


def display_protocol(ticket_id):
    st.code(protocol(ticket_id), language=None)


def persist_pending(db, settings):
    """A tentativa fica na sessão até o banco confirmar a gravação."""
    payload = st.session_state.get("pending_ticket")
    if not payload:
        return
    try:
        saved = db.create_ticket(payload)
    except ServiceError:
        st.session_state["pending_error"] = True
        return

    state = send_notification(db, saved, settings)
    st.session_state["receipt"] = {
        "id": saved["id"], "created_at": saved["created_at"], "email_status": state,
    }
    st.session_state["last_success"] = time.monotonic()
    st.session_state.pop("pending_ticket", None)
    st.session_state.pop("pending_error", None)
    st.rerun()


def public_page(db, settings):
    st.subheader("Abra seu chamado")
    st.write("Informe o que aconteceu ou o que precisa de atenção. Ao concluir, você receberá um protocolo.")

    if st.session_state.get("receipt"):
        receipt = st.session_state["receipt"]
        st.success("Chamado registrado com sucesso!")
        st.write(f"Registrado em **{format_date(receipt['created_at'])}** (horário de Brasília).")
        st.caption("Seu protocolo — copie e guarde para futuras consultas à administração.")
        display_protocol(receipt["id"])
        if receipt["email_status"] == "enviado":
            st.info("A notificação foi aceita pelo serviço de e-mail da administração.")
        else:
            st.warning("O chamado está salvo. A notificação por e-mail ainda não foi confirmada.")
        st.caption("O protocolo confirma o registro, não a execução ou o prazo de atendimento.")
        if st.button("Abrir outro chamado", type="primary"):
            st.session_state.pop("receipt", None)
            st.session_state["form_number"] = st.session_state.get("form_number", 0) + 1
            st.rerun()
        return

    if st.session_state.get("pending_ticket"):
        st.warning(
            "Ainda não conseguimos confirmar o registro. Mantenha esta página aberta "
            "e tente novamente: a mesma tentativa utiliza o mesmo protocolo."
        )
        display_protocol(st.session_state["pending_ticket"]["id"])
        if st.button("Tentar confirmar o registro", type="primary"):
            with st.spinner("Confirmando registro..."):
                persist_pending(db, settings)
            if st.session_state.get("pending_error"):
                st.error("Conexão indisponível. Aguarde e tente novamente.")
        st.caption("Não abra mais um chamado sobre este mesmo relato antes de confirmar.")
        return

    form_number = st.session_state.get("form_number", 0)
    def key(name):
        return f"public_{form_number}_{name}"

    st.info("Em situações de risco imediato, acione os canais de emergência e de segurança do condomínio. Não aguarde o chamado.")

    with st.form(f"public_form_{form_number}", clear_on_submit=False):
        st.markdown("#### 1. Identificação")
        name = st.text_input("Nome completo *", placeholder="Ex.: Maria Silva", max_chars=120, key=key("name"))
        left, right = st.columns(2)
        with left:
            tower = st.text_input("Torre ou bloco *", placeholder="Ex.: Torre A", max_chars=40, key=key("tower"))
        with right:
            unit = st.text_input("Apartamento / unidade *", placeholder="Ex.: 302", max_chars=30, key=key("unit"))
        email = st.text_input("E-mail de contato *", placeholder="seuemail@exemplo.com", max_chars=254,
                              key=key("email"), help="Utilizado pela administração caso precise entrar em contato.")

        st.markdown("#### 2. O que aconteceu?")
        left, right = st.columns([3, 2])
        with left:
            category = st.selectbox("Categoria *", CATEGORIES, index=None,
                                    placeholder="Selecione a categoria", key=key("category"))
        with right:
            priority = st.selectbox("Prioridade percebida *", PRIORITIES, key=key("priority"),
                                    help="A prioridade final será avaliada pela administração.")
        subject = st.text_input("Assunto *", placeholder="Ex.: iluminação apagada na garagem",
                                max_chars=120, key=key("subject"))
        description = st.text_area(
            "Descrição detalhada *", height=160, max_chars=3000, key=key("description"),
            placeholder="Informe o local, o que ocorreu, quando percebeu e o que solicita à administração.",
        )

        st.markdown("#### 3. Envio")
        st.caption(
            "Seus dados e seu relato serão armazenados para atendimento pela administração, "
            "que também receberá uma cópia por e-mail. Evite informar senhas, documentos, "
            "dados bancários, dados de saúde ou informações pessoais de terceiros."
        )
        consent = st.checkbox(
            "Estou ciente do uso dos meus dados para registro e atendimento deste chamado. *",
            key=key("consent"),
        )
        st.caption("* Campos obrigatórios.")
        submitted = st.form_submit_button("Registrar chamado", type="primary", width="stretch")

    if submitted:
        last = st.session_state.get("last_success")
        if last is not None and time.monotonic() - last < 30:
            st.warning("Aguarde 30 segundos após o último registro antes de abrir outro chamado.")
            return
        try:
            payload = new_ticket({
                "nome": name, "torre": tower, "unidade": unit, "email": email,
                "categoria": category, "prioridade": priority,
                "assunto": subject, "descricao": description, "consentimento": consent,
            })
        except ValidationError as error:
            st.error(str(error))
            return
        st.session_state["pending_ticket"] = payload
        with st.spinner("Registrando chamado e notificando a administração..."):
            persist_pending(db, settings)
        st.rerun()


def admin_guard(db, settings):
    """Sem token válido e UID permitido, não executa nenhuma consulta administrativa."""
    if not settings.admin_ready:
        st.warning("O acesso administrativo ainda não foi configurado.")
        return False

    session = st.session_state.get("admin_session")
    if session:
        try:
            valid = db.is_admin(session)
        except ServiceError as error:
            if error.status in (401, 403):
                valid = False
            else:
                st.error("Não foi possível validar o acesso. Tente atualizar a página.")
                if st.button("Sair da sessão"):
                    st.session_state.pop("admin_session", None)
                    st.rerun()
                return False
        if valid:
            return True
        st.session_state.pop("admin_session", None)
        st.warning("Sua sessão expirou ou foi invalidada. Entre novamente.")

    st.subheader("Acesso administrativo")
    st.caption("Área exclusiva do responsável autorizado no Supabase Auth.")
    with st.form("admin_login", clear_on_submit=True):
        email = st.text_input("E-mail do administrador", max_chars=254)
        password = st.text_input("Senha", type="password", max_chars=200)
        login = st.form_submit_button("Entrar", type="primary", width="stretch")
    if login:
        if not email.strip() or not password:
            st.error("Preencha o e-mail e a senha.")
        else:
            try:
                st.session_state["admin_session"] = db.sign_in(email, password)
                st.rerun()
            except ServiceError:
                st.error("Não foi possível entrar. Verifique suas credenciais e autorização.")
    return False


def admin_page(db, settings):
    if not admin_guard(db, settings):
        return

    title, actions = st.columns([4, 1])
    with title:
        st.subheader("Painel da administração")
        st.caption("Acompanhe os relatos, analise prioridades e registre providências.")
    with actions:
        if st.button("Sair", width="stretch"):
            session = st.session_state.pop("admin_session", None)
            try:
                db.sign_out(session)
            except ServiceError:
                pass  # sessão local termina mesmo se a API estiver indisponível
            st.rerun()

    if not settings.email_ready:
        st.warning("E-mail ainda não configurado. Os registros permanecem salvos no Supabase.")

    st.markdown("#### Chamados")
    a, b, c, d = st.columns(4)
    with a:
        status = st.selectbox("Status", ("Todos",) + STATUSES)
    with b:
        category = st.selectbox("Categoria", ("Todas",) + CATEGORIES)
    with c:
        priority = st.selectbox("Prioridade", ("Todas",) + PRIORITIES)
    with d:
        notify = st.selectbox("Notificação", ("Todas",) + EMAIL_STATES,
                              format_func=lambda item: {
                                  "Todas": "Todas", "pendente": "Pendente",
                                  "enviado": "Aceita pelo provedor", "falha": "Falha",
                              }[item])
    search = st.text_input("Localizar pelo protocolo completo", placeholder="SP-...", max_chars=50)
    search_id = None
    if search.strip():
        try:
            search_id = parse_protocol(search)
        except ValidationError as error:
            st.warning(str(error))
            return

    filters = (
        None if status == "Todos" else status,
        None if category == "Todas" else category,
        None if priority == "Todas" else priority,
        None if notify == "Todas" else notify,
        search_id,
    )
    if st.session_state.get("admin_filters") != filters:
        st.session_state["admin_filters"] = filters
        st.session_state["admin_offset"] = 0
    offset = st.session_state.get("admin_offset", 0)
    page_size = 25
    try:
        records = db.list_tickets(*filters, offset=offset, limit=page_size + 1)
    except ServiceError:
        st.error("Não foi possível consultar os chamados. Verifique a conexão com o Supabase.")
        return
    more = len(records) > page_size
    rows = records[:page_size]

    # Indicadores da página atual, não totais do banco.
    a, b, c = st.columns(3)
    a.metric("Nesta página", len(rows))
    b.metric("Em aberto / em andamento", sum(r["status"] not in ("Concluído", "Encerrado") for r in rows))
    c.metric("E-mails não confirmados", sum(r["email_status"] != "enviado" for r in rows))

    if rows:
        st.dataframe(
            [
                {
                    "Protocolo": protocol(r["id"]), "Data": format_date(r["created_at"]),
                    "Unidade": f"{r['torre']} / {r['unidade']}",
                    "Assunto": r["assunto"], "Categoria": r["categoria"],
                    "Prioridade": r["prioridade"], "Status": r["status"],
                    "E-mail": {"pendente": "Pendente", "falha": "Falha", "enviado": "Aceito"}[r["email_status"]],
                }
                for r in rows
            ],
            width="stretch", hide_index=True,
        )
    else:
        st.info("Nenhum chamado encontrado com os filtros desta página.")
    previous, page, next_page = st.columns([1, 2, 1])
    if previous.button("Anterior", disabled=offset == 0, width="stretch"):
        st.session_state["admin_offset"] = max(offset - page_size, 0)
        st.rerun()
    page.caption(f"Página {offset // page_size + 1} · até {page_size} chamados por página")
    if next_page.button("Próxima", disabled=not more, width="stretch"):
        st.session_state["admin_offset"] = offset + page_size
        st.rerun()
    if not rows:
        return

    st.divider()
    st.markdown("#### Detalhes e encaminhamento")
    by_id = {r["id"]: r for r in rows}
    selected = st.selectbox(
        "Selecione o chamado",
        list(by_id),
        format_func=lambda uid: f"{by_id[uid]['assunto']} · {protocol(uid)}",
    )
    ticket = by_id[selected]
    with st.container(border=True):
        st.text(ticket["assunto"])
        st.caption("Protocolo")
        display_protocol(ticket["id"])
        first, second = st.columns(2)
        with first:
            st.caption("Morador")
            st.text(ticket["nome"])
            st.caption("Unidade")
            st.text(f"{ticket['torre']} / {ticket['unidade']}")
            st.caption("E-mail de contato")
            st.text(ticket["email"])
        with second:
            st.caption("Categoria e prioridade")
            st.text(f"{ticket['categoria']} · {ticket['prioridade']}")
            st.caption("Data de abertura")
            st.text(format_date(ticket["created_at"]))
            st.caption("Última atualização")
            st.text(format_date(ticket["updated_at"]))
        st.text_area("Relato do morador", value=ticket["descricao"], height=160, disabled=True,
                     key=f"relato_{selected}")

    # Chave incorpora a versão, para refletir atualizações após o rerun.
    version = f"{selected}_{ticket['updated_at']}"
    with st.form(f"admin_update_{version}"):
        new_status = st.selectbox("Status do atendimento", STATUSES,
                                  index=STATUSES.index(ticket["status"]), key=f"status_{version}")
        responsible = st.text_input("Responsável pelas providências", value=ticket.get("responsavel") or "",
                                    max_chars=120, key=f"responsavel_{version}")
        notes = st.text_area("Observações internas / providências", value=ticket.get("observacao_interna") or "",
                             height=150, max_chars=3000, key=f"notes_{version}")
        update = st.form_submit_button("Salvar atualização", type="primary", width="stretch")
    if update:
        try:
            db.update_ticket(selected, new_status, responsible, notes)
            st.session_state["admin_feedback"] = ("success", "Chamado atualizado com sucesso.")
            st.rerun()
        except (ValidationError, ServiceError):
            st.error("Não foi possível salvar a atualização. Verifique os dados e tente novamente.")

    st.markdown("#### Notificação por e-mail")
    if ticket["email_status"] == "enviado":
        st.success(f"Aceita pelo serviço de e-mail em {format_date(ticket.get('email_enviado_em'))}.")
        st.caption("A aceitação não confirma que a mensagem chegou à caixa de entrada.")
    else:
        st.warning("Notificação pendente ou com falha.")
        if st.button("Tentar enviar cópia da abertura", disabled=not settings.email_ready):
            # Releitura para não reenviar uma notificação já marcada como enviada.
            try:
                fresh = db.get_ticket(selected)
                if not fresh:
                    raise ServiceError("Supabase")
                state = send_notification(db, fresh, settings)
                if state == "enviado":
                    st.session_state["admin_feedback"] = ("success", "Notificação aceita pelo serviço de e-mail.")
                else:
                    st.session_state["admin_feedback"] = ("warning", "Envio não confirmado. Verifique o provedor e tente novamente.")
                st.rerun()
            except ServiceError:
                st.error("Não foi possível consultar o chamado para envio.")


try:
    settings = get_settings()
except ValidationError:
    st.warning("A central está em configuração. A administração precisa conectar o projeto ao Supabase.")
    st.stop()

db = Supabase(settings)
page = st.radio("Área de acesso", ("Morador", "Administração"), horizontal=True, label_visibility="collapsed")
if page == "Morador":
    public_page(db, settings)
else:
    if st.session_state.get("admin_feedback"):
        mode, message = st.session_state.pop("admin_feedback")
        if mode == "success":
            st.success(message)
        else:
            st.warning(message)
    admin_page(db, settings)

st.divider()
st.caption("Sensia Pampulha · Central de chamados · Atendimento pela administração do condomínio.")
