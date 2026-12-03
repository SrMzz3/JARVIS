# Deploy on Render

This repository's Render Blueprint deploys the JARVIS Command Center: the FastAPI
backend and the web interface served by the same application.

## Create the service

1. Open Render's **New Blueprint** flow and connect the GitHub repository
   containing this project.
2. Select the `main` branch and apply the Blueprint.
3. Render installs the lightweight web dependencies, installs this project
   without pulling optional AI/desktop packages, and starts Uvicorn using the
   platform-provided `PORT`.
4. Wait for the `/health` health check to pass.
5. In the Render service's **Environment** page, retrieve the generated
   `JARVIS_WEB_PASSWORD`. The login username is `jarvis`; the password is the generated `JARVIS_WEB_PASSWORD` value.

The Blueprint generates a password automatically. Do not commit credentials
or paste them into source files. The health endpoint is public; the web UI and
API routes require an authenticated browser session. The login screen issues a signed, HttpOnly cookie; “Manter conectado” keeps it valid for 30 days, while a normal session expires after 12 hours. The public `/health` endpoint remains available for platform health checks.

## AI providers

The web service can start without an AI provider, but chat responses require a
provider configured in `$JARVIS_HOME/providers.toml` and its API key supplied
as a Render environment secret. Configure a provider supported by
`openjarvis.jarvis_core.providers`; never put the key in the repository.
The Render Blueprint intentionally does not assume which provider or key the
owner wants to use.

## Free-tier limitations

Render's free web services spin down after inactivity and may take about a
minute to wake. Their filesystem is ephemeral: data written to
`$JARVIS_HOME`, including the SQLite database, history, tasks, and provider
configuration, can be lost after a restart, spin-down, or redeploy. The
Blueprint uses `/tmp/jarvis` for runtime state, so treat this deployment as a
temporary demo, not durable storage. Do not store important personal data or
credentials in the free instance.
