"""Create or reset the dedicated school-demo account on the deployed server."""
import os
import sys
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from openjarvis.jarvis_core.web import _auth_connection, _password_hash  # noqa: E402

USERNAME = os.getenv("JARVIS_DEMO_USERNAME", "jarvis_full_teste")
PASSWORD = os.getenv("JARVIS_DEMO_PASSWORD", "JARVIS-FullTest-2026!")

with _auth_connection() as conn:
    row = conn.execute("SELECT id FROM users WHERE username=? COLLATE NOCASE", (USERNAME,)).fetchone()
    if row:
        conn.execute("UPDATE users SET password_hash=? WHERE id=?", (_password_hash(PASSWORD), row["id"]))
        print(f"Conta de demonstração atualizada: {USERNAME}")
    else:
        conn.execute(
            "INSERT INTO users(id, username, password_hash, created_at) VALUES (?, ?, ?, ?)",
            (uuid.uuid4().hex, USERNAME, _password_hash(PASSWORD), int(time.time())),
        )
        print(f"Conta de demonstração criada: {USERNAME}")
print("Use apenas esta conta de demonstração para a avaliação; nunca use sua senha pessoal.")
