# Neon PostgreSQL for JARVIS

The hosted website and Android app use the same FastAPI backend and the same `DATABASE_URL`.
The backend stores accounts, sessions, OAuth connections, and account preferences in shared tables.
Conversation memory and per-user runtime data live in separate PostgreSQL schemas derived from the
internal user ID, so one account cannot read another account's history.

## Configure the free Neon database

1. Create one PostgreSQL project on Neon using the Free plan.
2. In the Neon dashboard, open **Connect** and select the pooled connection option (the hostname
   includes `-pooler`).
3. Copy the PostgreSQL connection string. Keep it private; do not put it in GitHub, the Android app,
   screenshots, or chat messages.
4. In the Render service `jarvis-command-center`, open **Environment** and add `DATABASE_URL` with
   that connection string as its value. Save changes and let Render redeploy.
5. After deployment, check `https://jarvis-command-center-htlc.onrender.com/health/database`.
   A healthy configured database returns `{"ok":true,"database":true}`.

The first authenticated request creates the required tables and the user's isolated schema. The
old SQLite test accounts and conversations are intentionally not migrated; the PostgreSQL database
starts clean. Both the site and app must continue to use the same backend URL.

Use the pooled endpoint because each active account runtime holds a database connection. The backend
sets each user's `search_path` transaction-locally, which is compatible with transaction pooling.
