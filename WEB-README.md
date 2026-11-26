# JARVIS — versão web local

## O que esta versão executa

- Interface Command Center em HTML/CSS/JavaScript.
- Backend FastAPI em Python.
- Runtime autoral Jarvis Core, com memória e tarefas persistentes em SQLite.
- Sessão padrão compartilhada: `main`.
- Autonomia em modo `strict`; consultores externos desativados por padrão.
- Servidor limitado a `127.0.0.1` nesta versão.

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

Não exponha a porta 8765 à rede local ou à Internet. Esta versão é local e não implementa autenticação remota. O Core começa com autonomia estrita, consultores externos desativados e acesso a arquivos limitado a `~/Jarvis`.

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
