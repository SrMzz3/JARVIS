# Frankenstein Jarvis

Repositório combinado: base OpenJarvis + Jarvis Core autoral (Etapas 1–3).

- Base OpenJarvis original: `README.md` e `LICENSE`.
- Núcleo autoral e instruções: `docs/jarvis-core/`.
- Interface web autoral: `web/`, servida pelo runtime do Jarvis Core.
- Testes do núcleo: `tests/jarvis_core/`.

## Estado atual

O Jarvis Core mantém runtime, memória SQLite, tarefas, planejamento e permissões próprios. A interface web autoral já conversa com esse runtime e oferece chat, histórico, atividades, módulos, visão de inteligência, status do núcleo e diagnóstico local de CPU/RAM/armazenamento. O módulo de voz do navegador está presente, sujeito às permissões e capacidades do navegador.

A GUI React/Tauri e os agentes/canais upstream do OpenJarvis continuam separados do runtime autoral. Gmail, WhatsApp, GitHub, VS Code, jogos e pesquisa web aparecem como módulos planejados até que adaptadores reais sejam implementados e testados. A interface não os apresenta como conectados.

Comece pelo guia `docs/jarvis-core/integracao-openjarvis.md`.
