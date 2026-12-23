# Sensia Pampulha — Central de Chamados

MVP de um portal de gestão condominial, desenvolvido em **Python + Streamlit + Supabase**.

O primeiro módulo centraliza relatos e solicitações dos moradores, para análise e encaminhamento pelo síndico ou conselho. O projeto foi pensado para evoluir posteriormente para acessos, finanças, contas, manutenção e outros controles.

## 1. Funcionalidades

### Morador — acesso público por link

- Formulário com nome, torre/bloco, apartamento, e-mail de contato, categoria, prioridade, assunto e descrição;
- Ciência sobre o uso dos dados;
- Validação dos campos obrigatórios;
- Registro persistente no Supabase e geração de um protocolo único (`SP-<UUID>`);
- Notificação automática de abertura, com cópia do relato, destinada inicialmente a **paulo.tq82@gmail.com**;
- Confirmação na tela, sem expor os chamados de outros moradores.

### Administração — área restrita

- Autenticação por e-mail e senha via Supabase Auth;
- Apenas o usuário cujo UUID estiver configurado em `ADMIN_USER_ID` pode acessar o painel;
- Consulta paginada, filtros por status, categoria, prioridade e situação da notificação;
- Busca por protocolo completo;
- Atualização de status, responsável e observações internas;
- Acompanhamento de notificações e tentativa manual de envio quando necessário.

**Fluxo de atendimento:** Aberto → Em análise → Em atendimento → Concluído ou Encerrado. A administração pode ajustar o status conforme o caso; a aplicação não impõe uma máquina de estados nesta primeira versão.

## 2. Arquitetura

```text
Morador
   │ formulário público
   ▼
Streamlit (servidor Python)
   ├── Supabase Data API / PostgreSQL ──► registro do chamado
   └── Resend API ──► cópia de abertura para o Gmail da administração

Administração
   │ login via Supabase Auth + verificação do UUID permitido
   ▼
Painel Streamlit ──► consulta e atualização via Supabase Data API
```

A biblioteca padrão do Python faz as chamadas HTTPS ao Supabase e ao Resend. Isso elimina a necessidade de manter dependências diretas de SDKs específicos. O banco é obrigatório para guardar chamados; a indisponibilidade do provedor de e-mail não impede o registro.

## 3. Estrutura do repositório

```text
sensia-pampulha/
├── app.py                  # interface Streamlit
├── backend.py              # validação, persistência, autenticação e e-mail
├── requirements.txt        # dependências Python
├── supabase.sql            # criação da tabela e configurações de segurança
├── secrets.example.toml    # MODELO sem credenciais reais
├── .gitignore              # evita publicar segredos e arquivos temporários
├── .streamlit/
│   └── config.toml         # identidade visual e configurações
├── tests/
│   ├── test_backend.py     # testes unitários com APIs simuladas
│   └── test_app.py         # testes de fluxo da aplicação Streamlit
└── README.md
```

**Extraia o ZIP inteiro e preserve a estrutura, inclusive os arquivos ocultos.** O `app.py` depende do `backend.py`. O arquivo real `.streamlit/secrets.toml` não está incluído e nunca deve ser publicado.

## 4. Configurar o Supabase

1. Acesse <https://supabase.com/dashboard> e crie um projeto.
2. Abra **SQL Editor → New query**.
3. Copie todo o conteúdo do arquivo `supabase.sql` e execute. Deve ser criada a tabela `public.chamados`.
4. Em **Connect** ou nas configurações do projeto, localize a URL do projeto (ex.: `https://xxxx.supabase.co`) e as chaves da API.
5. Copie a **Secret key** (`sb_secret_...`) para uso exclusivo no servidor e a **Publishable key** (`sb_publishable_...`) para autenticação. O código também aceita as chaves JWT legadas `service_role` e `anon`, respectivamente, mas prefira as novas chaves.
6. Em **Authentication → Users**, adicione um usuário administrador (por exemplo, o e-mail do responsável), atribua uma senha forte e confirme o e-mail ao criar o usuário, de acordo com as opções do painel.
7. Copie o **User UID** (UUID) desse usuário. Ele será o valor de `ADMIN_USER_ID`.
8. Não é necessário criar usuários para os moradores neste MVP. Se não houver outro uso do Auth no projeto, desabilite o cadastro público de novos usuários e mantenha apenas as contas administrativas autorizadas.

> Nunca coloque a chave secreta do Supabase no código-fonte, em JavaScript, em consultas públicas, em mensagens ou no GitHub. Ela tem privilégios elevados. A tabela tem RLS habilitada, sem políticas públicas, e apenas o servidor Streamlit a acessa. A chave publishable não dá acesso direto aos dados desta tabela.

O script é destinado a um projeto Supabase novo. Se já existir uma tabela com o mesmo nome ou políticas anteriores, revise o esquema, as concessões de acesso e as políticas antes de executar. Não execute alterações destrutivas em um banco existente.

### Principais dados armazenados

| Grupo | Campos |
|---|---|
| Identificação | UUID, data de abertura, última atualização |
| Morador | Nome, torre/bloco, unidade, e-mail |
| Relato | Categoria, prioridade, assunto, descrição |
| Ciência | Data do registro da ciência, versão do aviso |
| Atendimento | Status, responsável, observações internas |
| Notificação | Estado, identificador do e-mail, data de aceite pelo provedor |

O protocolo apresentado é derivado do UUID completo. As datas do banco são armazenadas como timestamps com fuso; a interface adota horário de Brasília (UTC−3).

## 5. Configurar a notificação por e-mail

Foi escolhido o **Resend** como serviço de envio por HTTPS, em vez de depender de SMTP, senha de aplicativo do Gmail ou de uma porta SMTP liberada no ambiente de hospedagem.

1. Crie uma conta em <https://resend.com/>. Para o primeiro teste, utilize, se possível, o próprio e-mail de destino `paulo.tq82@gmail.com`.
2. Em **API Keys**, crie uma chave com permissão de envio (*Sending access*) e copie-a para `RESEND_API_KEY`.
3. Para testar, o remetente pode ser `Sensia Pampulha <onboarding@resend.dev>`. O remetente de teste do Resend só envia ao e-mail associado à própria conta Resend.
4. Para uso regular, verifique um domínio sob sua administração no Resend e use um remetente desse domínio, por exemplo `Sensia Pampulha <chamados@seu-dominio.com.br>`.
5. Mantenha `EMAIL_TO = "paulo.tq82@gmail.com"` para receber a cópia da abertura.

O endereço de destino não é a credencial de envio. Não é necessário fornecer a senha do Gmail.

A mensagem contém protocolo, data, identificação, contato, categoria, prioridade, assunto e descrição. Ela é enviada **após** o registro do chamado. Não inclui observações internas.

Estados da notificação:

- **pendente**: envio não tentado ou registro da confirmação indisponível;
- **enviado**: o Resend aceitou a mensagem; não garante entrega na caixa de entrada;
- **falha**: o provedor retornou erro, ou a comunicação com ele falhou.

Caso ocorra falha, o registro continua disponível no painel. O administrador pode tentar enviar a cópia novamente. O envio usa uma chave de idempotência por chamado (o Resend mantém a chave por 24 horas). Se a API aceitou o e-mail mas não foi possível registrar essa informação no Supabase, uma tentativa após a janela de idempotência pode gerar uma cópia duplicada. O MVP não possui fila de envio em segundo plano nem webhook de confirmação de entrega.

## 6. Segredos (configuração)

Use o arquivo `secrets.example.toml` como modelo. Preencha os valores reais apenas no ambiente local ou na tela **Secrets** da aplicação publicada.

| Variável | O que informar |
|---|---|
| `SUPABASE_URL` | URL HTTPS base do projeto |
| `SUPABASE_SECRET_KEY` | Chave secreta de servidor (ou service_role legada) |
| `SUPABASE_PUBLISHABLE_KEY` | Chave publishable (ou anon legada) |
| `ADMIN_USER_ID` | UUID do administrador criado no Supabase Auth |
| `RESEND_API_KEY` | Chave de envio do Resend |
| `EMAIL_FROM` | Remetente permitido no Resend |
| `EMAIL_TO` | paulo.tq82@gmail.com |

Localmente, copie o modelo para `.streamlit/secrets.toml`. Em alternativa, as variáveis de ambiente com os mesmos nomes são aceitas.

```toml
SUPABASE_URL = "https://SEU-PROJETO.supabase.co"
SUPABASE_SECRET_KEY = "sb_secret_SUBSTITUA"
SUPABASE_PUBLISHABLE_KEY = "sb_publishable_SUBSTITUA"
ADMIN_USER_ID = "UUID-DO-ADMINISTRADOR"
RESEND_API_KEY = "re_SUBSTITUA"
EMAIL_FROM = "Sensia Pampulha <onboarding@resend.dev>"
EMAIL_TO = "paulo.tq82@gmail.com"
```

A configuração de e-mail pode ficar ausente durante um teste de persistência, mas deverá ser preenchida para que a cópia seja enviada. Sem UUID e chave pública válidos, a área administrativa permanece indisponível.

## 7. Executar no computador

Recomenda-se Python 3.11 ou 3.12 (a versão 3.12 foi usada nos testes). O projeto não exige uma versão exata do Python, mas nenhum programa pode garantir compatibilidade com todas as versões presentes ou futuras. O `requirements.txt` informa apenas o mínimo de Streamlit para as APIs utilizadas, sem fixar uma versão exata.

### Windows (PowerShell)

```powershell
cd sensia-pampulha
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item secrets.example.toml .streamlit\secrets.toml
# Edite .streamlit\secrets.toml com suas credenciais, sem publicá-las.
.\.venv\Scripts\python.exe -m streamlit run app.py
```

### Linux / macOS

```bash
cd sensia-pampulha
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
cp secrets.example.toml .streamlit/secrets.toml
# Edite .streamlit/secrets.toml com suas credenciais, sem publicá-las.
.venv/bin/python -m streamlit run app.py
```

A aplicação abrirá normalmente em `http://localhost:8501`.

## 8. Publicar via GitHub e Streamlit Community Cloud

### GitHub

1. Acesse <https://github.com/new> e crie um repositório, sugestão: `sensia-pampulha`.
2. Extraia o ZIP. Envie os **arquivos e subpastas internos** da pasta `sensia-pampulha` para a raiz do repositório, mantendo os diretórios e nomes.
3. Inclua o `.gitignore` e o modelo `secrets.example.toml`. **Não envie** `.streamlit/secrets.toml` real, ambiente virtual, chaves de API nem dados de moradores.

Se utilizar Git no terminal, a partir da pasta do projeto:

```bash
git init
git add .
git commit -m "MVP central de chamados Sensia Pampulha"
git branch -M main
git remote add origin https://github.com/SEU-USUARIO/sensia-pampulha.git
git push -u origin main
```

Antes de fazer o commit, verifique com `git status` e `git check-ignore .streamlit/secrets.toml` que os segredos reais estão ignorados.

### Streamlit Community Cloud

1. Acesse <https://share.streamlit.io/> e conecte sua conta GitHub.
2. Escolha **Create app** e selecione seu repositório, branch `main` e caminho principal `app.py`.
3. Selecione um nome de aplicativo disponível, por exemplo `sensia-pampulha-chamados`.
4. Em **Advanced settings**, escolha uma versão de Python disponível compatível (recomenda-se 3.12).
5. Cole o TOML preenchido no campo **Secrets**, não no GitHub.
6. Clique em **Deploy**.
7. Ajuste a visibilidade da aplicação para permitir acesso dos moradores sem login no Streamlit Cloud. O painel administrativo tem autenticação própria no Supabase.
8. Copie o link real gerado pela plataforma. Exemplo ilustrativo, sujeito à disponibilidade: `https://sensia-pampulha-chamados.streamlit.app`.

Compartilhe apenas o link do app com os moradores após os testes abaixo. Não compartilhe credenciais ou o painel do Supabase.

## 9. Teste de aceite antes de compartilhar

- [ ] Abrir o link publicado numa janela anônima.
- [ ] Registrar um chamado fictício com todos os campos obrigatórios.
- [ ] Conferir a geração de protocolo.
- [ ] Confirmar a linha na tabela `chamados` pelo painel do Supabase.
- [ ] Confirmar o recebimento da cópia em `paulo.tq82@gmail.com`, inclusive na caixa de spam.
- [ ] Confirmar que a área Administração solicita login e não mostra dados a visitantes.
- [ ] Entrar com a conta autorizada; consultar o chamado pelo protocolo.
- [ ] Alterar o status, responsável e providências; confirmar após atualizar a página.
- [ ] Verificar que não há credenciais reais publicadas no GitHub.
- [ ] Simular em ambiente de testes uma falha de e-mail; verificar que o chamado se mantém no banco.
- [ ] Revisar o formulário em computador e celular.

### Testes automatizados

```bash
python -m unittest discover -s tests -v
```

Foram executados **16 testes automatizados** (validações, duplicidade, cabeçalhos de autenticação, autorização administrativa, e-mail e fluxos Streamlit) com Python 3.12 e Streamlit 1.69, usando serviços externos simulados. Todos passaram. A integração real com as suas contas Supabase/Resend e a implantação pública precisam ser testadas com as credenciais que você configurar.

## 10. Segurança, privacidade e limites do MVP

- A interface pública não consulta a tabela nem apresenta chamados anteriores. A sessão permite guardar o protocolo enquanto estiver aberta.
- A área administrativa valida um token do Supabase Auth e o UUID permitido antes de consultar ou atualizar os dados. É necessário entrar novamente após a expiração da sessão (no máximo uma hora).
- Há um intervalo de 30 segundos por sessão após um registro confirmado, mas **isso não substitui proteção antiabuso**. O link é público: não existe comprovação de que o visitante é morador, verificação do e-mail informado ou CAPTCHA. Antes de ampla divulgação, implemente também controle anti-spam no servidor e considere autenticação dos moradores.
- Defina com a administração quem pode consultar chamados, o prazo de retenção, o canal de privacidade e o procedimento de atendimento a solicitações dos titulares. Ajuste o aviso de privacidade antes do uso real. Evite relatos com dados sensíveis ou excessivos.
- Proteja a caixa de e-mail receptora, o Supabase e os acessos administrativos com senhas fortes e controles apropriados. A cópia por e-mail aumenta a superfície de armazenamento de dados pessoais.
- O MVP não implementa anexos, acompanhamento público de status, notificações ao morador, trilha histórica de alterações, autenticação multifator no próprio app, múltiplos administradores, backup automatizado ou regras de prazo/SLA.
- As observações internas representam o estado atual, não um histórico imutável. Se houver edição simultânea, a última gravação poderá prevalecer.
- Não há exclusão pelo aplicativo. Defina um procedimento autorizado de retenção e descarte diretamente na administração do banco.
- A chave secreta fica exclusivamente no servidor; não conceda permissões ou políticas públicas para a tabela.
- Para produção, avalie plano de hospedagem, cotas do banco e do serviço de envio, monitoramento, backup e manutenção das dependências.

Este projeto não substitui o regimento interno, os canais de emergência ou os processos formais do condomínio.

## 11. Evolução prevista

| Etapa | Módulo sugerido |
|---|---|
| 1 | Central de chamados — este MVP |
| 2 | Cadastro de moradores, unidades, perfis, autenticação e notificações |
| 3 | Acessos, visitantes e prestadores |
| 4 | Plano de manutenção, ordens de serviço, periodicidades e evidências |
| 5 | Contas a pagar, orçamento, despesas, receitas e prestação de contas |
| 6 | Indicadores, gestão documental, SLA e trilha de auditoria |

Sugestão técnica: à medida que o portal crescer, separar páginas Streamlit por módulo, introduzir tabelas relacionais específicas, RLS por perfil, migrações versionadas e testes de integração.

## Referências técnicas

- Streamlit Community Cloud: <https://docs.streamlit.io/deploy/streamlit-community-cloud>
- Streamlit Secrets: <https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/secrets-management>
- Supabase API keys: <https://supabase.com/docs/guides/api/api-keys>
- Supabase Row Level Security: <https://supabase.com/docs/guides/database/postgres/row-level-security>
- Supabase Auth: <https://supabase.com/docs/guides/auth>
- Resend: <https://resend.com/docs>
- Resend — idempotência: <https://resend.com/changelog/idempotency-keys>
