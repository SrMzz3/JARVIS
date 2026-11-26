# Frankenstein Jarvis — integração inicial

Este repositório reúne duas camadas que continuam separadas por design nesta primeira integração:

1. **OpenJarvis upstream**: a base original do projeto, preservada em seus módulos, CLI, agentes, engines, frontend e integrações.
2. **Jarvis Core**: o núcleo autoral adicionado em `src/openjarvis/jarvis_core/`, com interpretação determinística, planejamento, tarefas persistentes, memória aprovada, ferramentas locais, permissões e consultores externos opcionais.

A integração é feita dentro do mesmo pacote Python (`openjarvis`) e do mesmo repositório, sem sobrescrever os módulos upstream. O `Jarvis Core` é executável separadamente por enquanto; ele ainda não substitui nem está conectado automaticamente ao agente, à GUI, à voz ou aos canais do OpenJarvis. Essa conexão deve ser uma etapa posterior, feita por adaptadores explícitos e testes de regressão.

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
- O núcleo não implementa ainda pesquisa web própria, interface holográfica, voz ou sincronização móvel.

## Próximas integrações recomendadas

1. Adaptador do `Jarvis Core` para a camada de agentes do OpenJarvis, sem duplicar memória nem permissões.
2. Interface comum para ferramentas, com política de risco aplicada em um único ponto.
3. Adaptadores de voz e GUI que chamem o mesmo runtime.
4. Pesquisa web com fontes/citações, mantendo conteúdo externo como proposta até revisão.
5. Testes ponta a ponta e testes de segurança antes de habilitar automação no sistema operacional.

## Testes

```bash
PYTHONPATH=src pytest -q tests/jarvis_core
```

O teste `test_core_runs_without_google_rust_or_heavy_packages` pressupõe um interpretador iniciado sem pacotes pesados previamente carregados. Em ambientes de desenvolvimento que injetam `numpy` durante a inicialização do Python (como alguns ambientes gerenciados), esse teste pode falhar por causa do ambiente, mesmo que o núcleo não importe `numpy`. A execução isolada com `python -S` e os caminhos de dependências leves reproduz o cenário esperado.
