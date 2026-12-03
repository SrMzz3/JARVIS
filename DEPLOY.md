# Publicação do JARVIS

Este repositório guarda o código-fonte. O GitHub não executa o backend Python: GitHub Pages publica apenas arquivos estáticos. Para ter o JARVIS realmente online, publique o backend FastAPI em um serviço ASGI e mantenha o código no GitHub.

## Modos

- **Local:** `JARVIS_DEPLOYMENT=local` (padrão). Continua limitado a `127.0.0.1` e usa os recursos do computador onde roda.
- **Online:** `JARVIS_DEPLOYMENT=online`. Qualquer visitante pode criar uma conta na tela de acesso. Senhas são derivadas com PBKDF2-HMAC-SHA256; sessões usam tokens aleatórios armazenados como hash em SQLite e cookies HttpOnly/Secure/SameSite=Lax. Cada conta recebe seu próprio banco SQLite do JARVIS Core em `JARVIS_HOME/accounts/<id>/jarvis.db`. O endpoint `/health` fica público para health checks.

O modo online executa no servidor remoto. Ele não ganha acesso ao computador físico do usuário, aos programas instalados nele ou ao Ollama que roda no PC. Microfone e saída de voz continuam sendo recursos do navegador; inferência online precisa de um provedor configurado.

## PythonAnywhere (ASGI beta)

A hospedagem ASGI do PythonAnywhere ainda é experimental. Ela não oferece mapeamentos de arquivos estáticos, por isso o FastAPI serve os arquivos de `web/` diretamente. É necessário ter o recurso ASGI habilitado na conta.

1. Clone este repositório em `/home/SEU_USUARIO/Frankenstein-Jarvis`.
2. Crie um virtualenv Python 3.12 chamado `jarvis` e instale as dependências:

```bash
cd ~/Frankenstein-Jarvis
mkvirtualenv jarvis --python=python3.12
pip install -r requirements.txt
pip install --no-deps -e .
```

3. Copie `deploy/pythonanywhere/.jarvis.env.example` para `~/.jarvis.env`. Edite o arquivo com as chaves que realmente for usar. O cadastro de usuários é feito pela tela web. Ajuste `JARVIS_HOME` para seu diretório. Proteja o arquivo:

```bash
cp deploy/pythonanywhere/.jarvis.env.example ~/.jarvis.env
nano ~/.jarvis.env
chmod 600 ~/.jarvis.env
```

4. Configure o provedor de IA. Carregue as variáveis e copie o exemplo de configuração:

```bash
source ~/.jarvis.env
mkdir -p "$JARVIS_HOME"
cp deploy/pythonanywhere/providers.toml.example "$JARVIS_HOME/providers.toml"
```

O exemplo usa o endpoint compatível com OpenAI do Gemini. Confira se o modelo indicado continua disponível para sua conta. Mantenha a chave somente em variável de ambiente, nunca no TOML ou no Git.
5. Dê permissão de execução ao inicializador: `chmod +x deploy/pythonanywhere/start.sh`.
6. Crie a aplicação ASGI pelo procedimento oficial do PythonAnywhere e use como comando:

```text
/home/SEU_USUARIO/Frankenstein-Jarvis/deploy/pythonanywhere/start.sh
```

O inicializador lê `~/.jarvis.env`, configura o modo online e inicia Uvicorn no socket `DOMAIN_SOCKET` fornecido pela plataforma.

7. Após cada atualização do código, faça pull do repositório e recarregue a aplicação ASGI.

Observações:
- O modo ASGI do PythonAnywhere é beta/experimental e pode exigir habilitação. Consulte a documentação oficial antes de criar a aplicação.
- O plano/ambiente pode restringir conexões de saída para APIs externas. Verifique se o provedor escolhido está acessível.
- O armazenamento local do servidor pode não ser persistente em todos os planos. Faça backup do banco SQLite e não trate o disco do host como armazenamento permanente sem confirmar as regras do plano.
- Ollama não é uma dependência Python e não deve ser instalado por `requirements.txt`. Em hospedagem compartilhada, use um provedor de IA remoto; mantenha Ollama no modo local.

## GitHub

- Faça push do código para o repositório normalmente; o workflow `jarvis-core-check.yml` compila e testa o núcleo a cada push/PR.
- GitHub Pages pode hospedar somente uma página estática de apresentação/documentação. Não executa FastAPI, Python, SQLite nem Ollama.
- Nunca adicione `~/.jarvis.env`, `.env`, chaves, bancos de dados ou credenciais ao repositório.
