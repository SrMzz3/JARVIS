# Jarvis Core — Etapa 1: base leve, memória própria e permissões

Tudo que está aqui é novo; nenhum arquivo original do OpenJarvis foi alterado.

## Instalação leve

    bash scripts/install-lite.sh
    export OPENJARVIS_CONFIG=$PWD/configs/openjarvis/jarvis-lite.toml

Instala só `requirements-lite.txt` (sem datasets, numpy, torch, posthog, openai,
Google ou extensão Rust) e o projeto com `--no-deps`.

## Configuração

Arquivo opcional `~/.openjarvis/jarvis_core/settings.toml`:

    [permissions]
    autonomy = "strict"            # ou "balanced"
    allowed_dirs = ["~/Jarvis", "~/Documentos"]

Sem arquivo, a única pasta permitida é `~/Jarvis`. Mudar `JARVIS_HOME` troca o
diretório de dados.

## Módulos

- `memory/knowledge.py`: fatos com status `proposed`, `approved` ou `rejected`.
  Só os aprovados aparecem na busca. `teach` (usuário disse) já nasce aprovado;
  `propose` (pesquisa, dedução) espera revisão. `correct` e `forget` editam e apagam.
- `memory/history.py`: histórico de conversa, separado do conhecimento.
- `memory/tasks.py`: tarefas e etapas persistidas; `recover()` marca tarefas
  interrompidas por queda e `next_step()` retoma de onde parou.
- `permissions/policy.py`: níveis de risco. Destrutivo, externo e de sistema
  nunca são liberados automaticamente. Caminhos são resolvidos (symlink e `..`),
  e `~/.ssh`, `/etc`, arquivos `.env` e os dados do próprio Jarvis são sempre negados.
- `permissions/gate.py`: junta política, aprovador e auditoria. Sem aprovador,
  tudo que pede autorização é negado. `confirm_callback()` encaixa no `ToolExecutor`.

## Testes

    pytest tests/jarvis_core
