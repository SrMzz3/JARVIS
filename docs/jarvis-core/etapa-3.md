# Jarvis Core — Etapa 3: consultores externos com cota e troca automática

Acrescenta ao que as etapas 1 e 2 criaram. Nenhum arquivo original do OpenJarvis foi alterado.

## Princípio

O Jarvis só consulta uma IA externa quando as regras e o conhecimento aprovado não
resolvem, e só se você ativar e autorizar. A resposta de uma IA nunca vira verdade
sozinha: é guardada como **proposta** (`proposed`), com a origem `ia:<provedor>`,
e só entra nas buscas depois que você aprova.

## Ativação (nada é enviado por padrão)

1. Copie `configs/openjarvis/jarvis-providers.example.toml` para
   `~/.openjarvis/jarvis_core/providers.toml`, preencha o modelo e marque `enabled = true`.
   A ordem do arquivo é a prioridade: coloque gratuitos e locais primeiro.
2. Exporte a chave no ambiente (nunca no arquivo): `export GROQ_API_KEY=...`
3. Em `settings.toml`:

        [consult]
        enabled = true
        cross_check = 1      # 2 ou 3 compara respostas de provedores diferentes

4. `python -m openjarvis.jarvis_core --providers` mostra uso do dia e pausas.

Endereços, modelos e limites gratuitos mudam com o tempo: confira na documentação
de cada serviço, use suas próprias chaves e respeite os termos de uso.

## Como decide

Pedido desconhecido percorre, em ordem: conhecimento aprovado (sem rede) → ajuda
externa. Antes de enviar, o Jarvis pede autorização (`Risk.EXTERNAL`), listando os
provedores; a autorização vale até encerrar a sessão, e uma recusa é perguntada de novo.
Só a pergunta é enviada: nunca memória, histórico ou arquivos.

## Cota, pausas e troca

- `daily_requests` e `per_minute` por provedor. Provedor sem cota é pulado, sem gastar uso.
- HTTP 429: pausa pelo `Retry-After` (ou 60 s). Falha de credencial: pausa de 24 h.
  Três falhas de conexão seguidas: pausa de 5 min. Sucesso zera a contagem.
- Pausas e uso diário ficam no SQLite e sobrevivem a reinício.
- Não há rodízio de chaves nem tentativa de contornar limites.

## Transparência

Cada tentativa fica na tabela `consultations` (motivo, provedor, resultado e os
primeiros 200 caracteres do que foi enviado). Chaves são removidas de mensagens de erro.

## Limites conhecidos

- Só existe o tipo `openai_compatible` (cobre a maioria dos serviços e o Ollama local);
  novos tipos entram em `providers.config.KINDS` sem tocar o núcleo.
- A comparação do `cross_check` é uma heurística de palavras em comum, não prova de verdade.
- A pesquisa na internet (Etapa 4) ainda não existe: por ora o caminho é conhecimento → IA.
