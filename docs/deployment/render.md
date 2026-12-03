# Deploy on Render

The Render Blueprint deploys the FastAPI backend and web interface together.

## Create the service

1. Open Render's **New Blueprint** flow and connect this repository.
2. Select the `main` branch and apply the Blueprint.
3. Render installs `requirements.txt` and starts Uvicorn on the platform-provided `PORT`.
4. Wait for the `/health` check to pass, then open the service URL.
5. Choose **Criar conta** on the login screen. Registration is open to visitors.

Passwords are stored as PBKDF2-HMAC-SHA256 hashes. Browser sessions use random tokens; only their SHA-256 hashes are stored in SQLite. Cookies are HttpOnly, SameSite=Lax and Secure in online mode. “Manter conectado” keeps a session for 30 days; without it, the server-side session expires after 12 hours and the browser cookie is a session cookie. Logging out revokes the token in the database and clears the cookie.

Each account receives an independent JARVIS Core database at `$JARVIS_HOME/accounts/<user-id>/jarvis.db`. The account and session registry is `$JARVIS_HOME/accounts.sqlite3`. History, tasks, knowledge and provider state are therefore not shared between accounts.

## AI providers

The service can start without an AI provider, but intelligent chat responses require a provider configured in that account's `$JARVIS_HOME/accounts/<user-id>/providers.toml` and the corresponding API secret supplied through a secure environment configuration. Never commit API keys.

## Free-tier storage limitation

The Blueprint currently uses `/tmp/jarvis` on Render Free. That filesystem is ephemeral, and the free web service can spin down or be replaced. **Accounts, sessions, and per-user databases may be lost after a restart, spin-down, or redeploy.** This setup is suitable for testing the account flow, not for keeping important accounts or personal history. Before public production use, attach persistent storage and set `JARVIS_HOME` to its mount path, or move the SQLite files to a persistent host. SQLite should remain on a single persistent disk; do not place a live SQLite database on a network filesystem shared by multiple service instances.
