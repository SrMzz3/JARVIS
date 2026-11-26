# Jarvis Core — Etapa 2: interpretação, planejamento, execução e ferramentas locais

Acrescenta ao que a Etapa 1 criou. Nenhum arquivo original do OpenJarvis foi alterado.

## Uso

    python -m openjarvis.jarvis_core                  # conversa no terminal
    python -m openjarvis.jarvis_core -c "quanto é 2+3*4?"
    python -m openjarvis.jarvis_core --resume         # retoma tarefas interrompidas

Pedidos de arquivo só alcançam as pastas de `allowed_dirs` (padrão: `~/Jarvis`).
Para liberar outras, edite `~/.openjarvis/jarvis_core/settings.toml`:

    [permissions]
    autonomy = "strict"
    allowed_dirs = ["~/Jarvis", "~/Documentos"]

No modo `strict`, converter pede autorização a cada pedido. No `balanced`, criar
arquivo novo dentro das pastas permitidas não pede.

## Fluxo

`core.Jarvis.handle(texto)`:

1. `reasoning.parse`: regras em pt-BR e inglês, sem modelo de linguagem.
2. `planner.plan`: transforma a intenção em etapas, ou devolve uma pergunta.
3. As etapas são gravadas como tarefa, antes de executar.
4. `executor.Executor`: para cada etapa, declara o risco, passa pelo portão de
   permissões, executa e grava o resultado. Falhas temporárias tentam de novo
   (até `max_attempts`). Falhas definitivas e negações encerram a tarefa.
5. Pedido que as regras não entendem devolve `needs_assistance`.

## Ferramentas

`calculate` e `time_now` (sem arquivos), `list_files`, `find_file`, `open_file`,
`present`, `convert`, `remember` e `recall`. Cada ferramenta declara o próprio
risco em `action()`. `convert` usa LibreOffice, ffmpeg, ImageMagick e pdftotext,
nunca sobrescreve (cria `nome (1).pdf`) e nunca usa shell.

## Limites conhecidos

- O interpretador reconhece uma lista fechada de pedidos. Frases fora dela vão
  para `needs_assistance`; a ajuda externa vem na Etapa 3.
- Busca de arquivo por nome: se houver empate, ele pergunta em vez de escolher.
- Cada ferramenta precisa declarar o risco corretamente; o portão confia nisso.
