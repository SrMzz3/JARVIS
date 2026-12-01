# Frankenstein Jarvis — integração inicial

Este repositório reúne duas camadas que continuam separadas por design nesta primeira integração:

1. **OpenJarvis upstream**: a base original do projeto, preservada em seus módulos, CLI, agentes, engines, frontend e integrações.
2. **Jarvis Core**: o núcleo autoral adicionado em `src/openjarvis/jarvis_core/`, com interpretação determinística, planejamento, tarefas persistentes, memória aprovada, ferramentas locais, permissões e consultores externos opcionais.

A integração é feita dentro do mesmo pacote Python (`openjarvis`) e do mesmo repositório, sem sobrescrever os módulos upstream. O `Jarvis Core` continua sendo um runtime autoral separado. A interface web em `web/` já está conectada a ele por rotas locais FastAPI; ela inclui conversa, histórico, tarefas, módulos, visão de inteligência e diagnóstico somente leitura do dispositivo. O módulo de voz do navegador também está presente. A GUI React/Tauri, os agentes e os canais upstream ainda não compartilham automaticamente esse runtime; essa conexão exige adaptadores explícitos e testes de regressão.

## Executar o núcleo leve

Requer Python 3.10–3.13. Na raiz do projeto:

```bash
bash scripts/install-lite.sh
source .venv-lite/bin/activate
export OPENJARVIS_CONFIG="$PWD/configs/openjarvis/jarvis-lite.toml"
python -m openjarvis.jarvis_core
```

Comando único:

```bash
python -m openjarvis.jarvis_core -c "quanto é 2+3*4?"
```

Verificar consultores configurados:

```bash
python -m openjarvis.jarvis_core --providers
```

O perfil leve instala apenas as dependências de `requirements-lite.txt` e instala o pacote com `--no-deps`; ele não instala automaticamente os extras pesados do OpenJarvis.

## Consultores externos

Por padrão, consultas externas ficam desativadas. Para habilitá-las:

1. Copie `configs/openjarvis/jarvis-providers.example.toml` para `~/.openjarvis/jarvis_core/providers.toml`.
2. Configure modelos, URLs e limites; mantenha `enabled = false` para provedores que não deseja usar.
3. Guarde as chaves em variáveis de ambiente, nunca no TOML.
4. Em `~/.openjarvis/jarvis_core/settings.toml`, configure:

```toml
[consult]
enabled = true
cross_check = 1

[permissions]
autonomy = "strict"
allowed_dirs = ["~/Jarvis", "~/Documentos"]
```

A autorização para envio externo é solicitada pelo portão de permissões. O núcleo envia somente a pergunta, não o histórico, a memória ou arquivos. Respostas externas entram como propostas e não como conhecimento aprovado automaticamente.

## Segurança e limites

- Comece com `autonomy = "strict"` e diretórios permitidos mínimos.
- Revise cada ferramenta e o risco declarado por ela antes de adicionar novas ações.
- Não coloque chaves de API em arquivos versionados.
- Não habilite acesso amplo ao sistema ou automações destrutivas sem testes e aprovações explícitas.
- O roteador atual aceita provedores compatíveis com a API OpenAI; outros protocolos exigem adaptadores próprios.
- A comparação entre respostas de provedores é heurística, não verificação factual.
- A interface web atual é um Command Center responsivo, não uma GUI React/Tauri integrada nem um sistema holográfico completo.
- O módulo de voz depende do navegador, do microfone escolhido e das permissões concedidas; reconhecimento e fala precisam ser validados em cada dispositivo.
- Gmail, WhatsApp, GitHub, VS Code, jogos e pesquisa web ainda são módulos planejados na interface, não integrações funcionais.
- O endpoint de diagnóstico informa carga média do sistema no Linux (não porcentagem instantânea de CPU), memória e armazenamento; ele não controla processos nem altera o sistema.

## Próximas integrações recomendadas

1. Consolidar a identidade/persona do JARVIS e o contrato comum de ferramentas.
2. Adaptar GitHub e VS Code com escopo mínimo e operações de leitura como padrão.
3. Avaliar os requisitos e permissões de OAuth antes de qualquer integração de e-mail ou mensagens.
4. Implementar pesquisa web com fontes/citações, mantendo conteúdo externo como proposta até revisão.
5. Conectar a GUI React/Tauri e os agentes upstream sem duplicar memória nem permissões.
6. Testes ponta a ponta e testes de segurança antes de habilitar automação no sistema operacional.

## Testes

```bash
PYTHONPATH=src pytest -q tests/jarvis_core
```

O teste `test_core_runs_without_google_rust_or_heavy_packages` pressupõe um interpretador iniciado sem pacotes pesados previamente carregados. Em ambientes de desenvolvimento que injetam `numpy` durante a inicialização do Python (como alguns ambientes gerenciados), esse teste pode falhar por causa do ambiente, mesmo que o núcleo não importe `numpy`. A execução isolada com `python -S` e os caminhos de dependências leves reproduz o cenário esperado.
