# JARVIS — versão web

## O que esta versão executa

- Interface Command Center em HTML/CSS/JavaScript.
- Backend FastAPI em Python.
- Runtime autoral Jarvis Core, com memória e tarefas persistentes em SQLite.
- Sessão padrão compartilhada: `main`.
- Autonomia em modo `strict`; consultores externos desativados por padrão.
- Modo local limitado a `127.0.0.1` por padrão. Para publicação remota, use o modo online autenticado descrito em `DEPLOY.md`.

## Requisitos

- Python 3.12 (compatível com o projeto).
- Node.js 22.22+ e npm 11.19+ para compilar o frontend upstream.
- uv para criar e gerenciar o ambiente virtual.
- Rust/Cargo ficam disponíveis para a futura versão nativa Tauri, mas não são necessários para servir o site.

## Preparação

Na raiz do repositório:

```bash
./scripts/setup-web.sh
```

O script cria `.venv`, instala o conjunto Python leve e os requisitos mínimos do servidor, instala as dependências do frontend e compila o frontend upstream em `src/openjarvis/server/static`.

## Iniciar o Command Center do Core

```bash
./scripts/run-web.sh
```

Abra no navegador:

```
http://127.0.0.1:8765
```

## API local

- `GET /api/core/status`
- `GET /api/core/history?session=main`
- `GET /api/core/tasks`
- `POST /api/core/chat` com JSON `{"message":"Que horas são?","session":"main"}`
- `POST /api/core/resume` com JSON `{"session":"main"}`

## Segurança

No modo local, mantenha a porta 8765 em loopback. O modo online oferece cadastro aberto, login individual e cookies de sessão HttpOnly; publique somente atrás de HTTPS. Cada conta usa um banco SQLite separado para histórico e tarefas. O Core começa com autonomia estrita, consultores externos desativados e acesso a arquivos limitado às pastas configuradas. No modo online, ferramentas de computador operam no host remoto, não no PC do usuário.

Consulte `DEPLOY.md` para publicação no PythonAnywhere e integração com GitHub.

## Rust/Tauri

O toolchain Rust foi instalado no usuário para preparar o futuro app nativo. A versão web não compila nem executa Tauri; isso evita bibliotecas gráficas e dependências de sistema que não são necessárias para o navegador.

## Interface de voz

- O modo **Aprimorado · navegador** usa a API `SpeechRecognition` do navegador em português do Brasil. Pode oferecer reconhecimento melhor, mas o áudio pode ser enviado ao serviço de reconhecimento configurado pelo navegador e pode exigir internet.
- O modo **Privado · local** usa Vosk em WebAssembly. O áudio é processado no próprio dispositivo e não é enviado a um serviço externo de transcrição. O modelo português pequeno fica em `web/assets/models/vosk-model-small-pt-0.3.tar.gz` (cerca de 31 MB).
- Clique em **Ativar escuta**. A palavra de ativação é **“Jarvis”**: diga “Jarvis, [comando]” ou chame “Jarvis” e fale o comando em seguida.
- A escuta permanece ativa enquanto a página estiver aberta. O reconhecimento aprimorado reinicia a captura quando o serviço encerra uma sessão de escuta.
- O seletor de microfone fica disponível no modo local. O modo aprimorado usa a entrada selecionada pelo navegador/sistema.
- O JARVIS responde por voz após comandos reconhecidos por voz. **Parar fala** interrompe a resposta.
- A síntese de voz continua usando as vozes disponibilizadas pelo navegador/sistema.
- A precisão do modo local pode variar com o microfone, ruído ambiente e pronúncia.

## Provedores de IA e voz no Render

O runtime online lê os provedores das variáveis de ambiente do serviço (as chaves nunca ficam no repositório nem nos dados de cada conta):

- `GEMINI_API_KEY` — ativa Gemini (`GEMINI_MODEL`, padrão `gemini-2.5-flash`).
- `GROQ_API_KEY` — ativa Groq (`GROQ_MODEL`, padrão `openai/gpt-oss-20b`).
- `OLLAMA_BASE_URL` — endpoint OpenAI-compatible do Ollama. Em hospedagem, use uma URL HTTPS privada/túnel autenticado; `localhost` no Render não é o computador do usuário. `OLLAMA_MODEL` define o modelo (padrão `qwen2.5:1.5b`) e `OLLAMA_API_KEY_ENV` pode apontar para uma variável de token.
- `ELEVENLABS_API_KEY` — ativa voz de resposta; `ELEVENLABS_VOICE_ID` usa George por padrão e `ELEVENLABS_MODEL` usa `eleven_multilingual_v2`.

As consultas ao consultor externo ficam habilitadas por padrão, mas só usam provedores efetivamente configurados. A aprovação automática do runtime online é limitada ao consultor de IA solicitado pelo proprietário; outras ações externas e de sistema continuam bloqueadas sem aprovação interativa. O endpoint autenticado `GET /api/core/integrations` informa disponibilidade sem expor credenciais. O app usa `POST /api/core/speech` para receber áudio MP3 da ElevenLabs.


## External service connections (online deployment)

The authenticated API now exposes per-account OAuth connections for Google (Gmail, Calendar and Meet scopes), GitHub, Zoom and Meta/WhatsApp Business. OAuth state is short-lived and bound to the signed-in JARVIS account. Access tokens are encrypted at rest using `JARVIS_OAUTH_ENCRYPTION_KEY` (Fernet key). Configure the following Render environment variables before connecting accounts:

- `JARVIS_OAUTH_ENCRYPTION_KEY`: generate with `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`. Keep it private and stable; changing it makes previously stored tokens unreadable.
- `JARVIS_OAUTH_REDIRECT_URI`: `https://jarvis-command-center-htlc.onrender.com/oauth/callback`. Register this exact redirect URI in each provider console.
- Google Cloud OAuth web client: `GOOGLE_OAUTH_CLIENT_ID`, `GOOGLE_OAUTH_CLIENT_SECRET`; enable Gmail API, Google Calendar API and Google Meet REST API.
- GitHub OAuth App: `GITHUB_OAUTH_CLIENT_ID`, `GITHUB_OAUTH_CLIENT_SECRET`; callback URL must match the redirect URI.
- Zoom OAuth app: `ZOOM_OAUTH_CLIENT_ID`, `ZOOM_OAUTH_CLIENT_SECRET`; add meeting/user scopes required by the Zoom app.
- Meta app: `META_OAUTH_CLIENT_ID`, `META_OAUTH_CLIENT_SECRET`; WhatsApp Business also needs a Business account, Phone Number ID, webhook subscription and approved message templates before messaging is operational.

Authenticated endpoints: `/api/core/connections`, `/api/core/oauth/{google|github|zoom|whatsapp}/authorize`, `/api/core/gmail/messages`, `/api/core/calendar/events`, `/api/core/meet/create`, `/api/core/github/repos`, `/api/core/zoom/meetings`, and `/api/core/whatsapp/messages`. Google Meet can create a meeting space after Meet API access is enabled. WhatsApp send requires a connected Business account and `WHATSAPP_PHONE_NUMBER_ID`; the Cloud API does not expose a personal WhatsApp inbox.
