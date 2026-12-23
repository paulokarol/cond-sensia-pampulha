-- SENSIA PAMPULHA | MVP Central de Chamados
-- Execute uma vez no SQL Editor de um projeto Supabase novo.
-- Não contém credenciais nem dados pessoais.
begin;

create table if not exists public.chamados (
    id uuid primary key default gen_random_uuid(),
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now(),

    nome varchar(120) not null check (char_length(btrim(nome)) >= 3),
    torre varchar(40) not null check (char_length(btrim(torre)) >= 1),
    unidade varchar(30) not null check (char_length(btrim(unidade)) >= 1),
    email varchar(254) not null check (char_length(btrim(email)) >= 5),

    categoria text not null check (categoria in (
        'Manutenção e infraestrutura', 'Segurança e acessos',
        'Limpeza e conservação', 'Áreas comuns e convivência',
        'Financeiro e cobrança', 'Administração e documentação',
        'Sugestões e melhorias', 'Outros'
    )),
    prioridade text not null default 'Normal' check (prioridade in ('Normal', 'Alta')),
    assunto varchar(120) not null check (char_length(btrim(assunto)) >= 5),
    descricao varchar(3000) not null check (char_length(btrim(descricao)) >= 10),

    -- A aplicação só cria o registro após ciência explícita no formulário.
    ciencia_dados_em timestamptz not null default now(),
    versao_aviso_privacidade text not null default 'mvp-1',

    status text not null default 'Aberto' check (status in (
        'Aberto', 'Em análise', 'Em atendimento', 'Concluído', 'Encerrado'
    )),
    responsavel varchar(120) not null default '',
    observacao_interna varchar(3000) not null default '',

    -- 'enviado' significa que o serviço de e-mail aceitou a mensagem.
    email_status text not null default 'pendente'
        check (email_status in ('pendente', 'enviado', 'falha')),
    email_message_id text,
    email_enviado_em timestamptz,
    constraint chamados_email_confirmado check (
        email_status <> 'enviado'
        or (email_message_id is not null and email_enviado_em is not null)
    )
);

comment on table public.chamados is
    'Registros privados da central de chamados Sensia Pampulha.';
comment on column public.chamados.observacao_interna is
    'Anotações privativas da administração; nunca retornar ao formulário público.';
comment on column public.chamados.email_status is
    'Enviado = mensagem aceita pelo provedor, não confirmação de entrega.';

create index if not exists chamados_criacao_idx
    on public.chamados (created_at desc, id desc);
create index if not exists chamados_status_idx
    on public.chamados (status, created_at desc);
create index if not exists chamados_email_status_idx
    on public.chamados (email_status, created_at desc);

create or replace function public.sensia_atualizar_chamado()
returns trigger language plpgsql
set search_path = ''
as $$
begin
    new.updated_at := pg_catalog.now();
    return new;
end;
$$;

drop trigger if exists trg_sensia_chamados_updated_at on public.chamados;
create trigger trg_sensia_chamados_updated_at
before update on public.chamados
for each row execute function public.sensia_atualizar_chamado();

-- O navegador não tem acesso à tabela. O servidor Streamlit grava e,
-- somente depois da verificação do administrador, consulta e atualiza.
alter table public.chamados enable row level security;
revoke all on table public.chamados from public, anon, authenticated, service_role;
grant select, insert, update on table public.chamados to service_role;
-- Intencionalmente sem políticas públicas e sem permissão de DELETE para o app.
-- Nunca revele a chave secreta ou service_role.

commit;
