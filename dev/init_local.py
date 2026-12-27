"""Create only the isolated development database and a local test account."""
import os
import secrets
from pathlib import Path
from urllib.parse import urlsplit

from sqlalchemy import select

from learning import local_model
from learning.main import app  # Registers all API tables.
from learning.auth import digest, hasher
from learning.db import Base, Binding, User, engine, sessions

local = Path(__file__).resolve().parents[1] / ".local"
if (engine.url.host, engine.url.port, engine.url.database) != ("127.0.0.1", 55437, "postgres"):
    raise RuntimeError("Local bootstrap only supports the dedicated loopback database.")
default = local_model.URL if local_model.enabled(local_model.URL) else "http://127.0.0.1:18083"
agent = os.getenv("ALAN_LOCAL_QWENPAW", default).rstrip("/")
parsed = urlsplit(agent)
if (parsed.scheme not in ("http", "https") or parsed.hostname not in ("127.0.0.1", "localhost", "::1")
        or parsed.username is not None or parsed.query or parsed.fragment or not parsed.port):
    raise ValueError("Expected ALAN_LOCAL_QWENPAW to be a loopback HTTP URL with an explicit port.")
Base.metadata.create_all(engine)
# The source export includes the original classroom snapshot but not its migrations.
with engine.begin() as conn:
    conn.exec_driver_sql("""
        ALTER TABLE lessons
          ADD COLUMN IF NOT EXISTS revision integer NOT NULL DEFAULT 0,
          ADD COLUMN IF NOT EXISTS teacher varchar(120) NOT NULL DEFAULT '',
          ADD COLUMN IF NOT EXISTS location varchar(120) NOT NULL DEFAULT '',
          ADD COLUMN IF NOT EXISTS teaching_week integer,
          ADD COLUMN IF NOT EXISTS week_pattern varchar(8) NOT NULL DEFAULT 'all'
    """)
password = local / "login-password"
if not password.exists():
    password.write_text(secrets.token_urlsafe(16), encoding="ascii")
with sessions.begin() as db:
    user = db.scalar(select(User).where(User.name == "workspace"))
    if not user:
        user = User(name="workspace", password_hash=hasher.hash(password.read_text(encoding="ascii").strip()))
        db.add(user)
        db.flush()
    binding = db.get(Binding, user.id)
    if not binding:
        binding = Binding(owner=user.id, tool_digest=digest(secrets.token_urlsafe(40)))
        db.add(binding)
    binding.deeptutor = "http://127.0.0.1:18082/" + os.environ["ALAN_LOCAL_WORKSPACE_KEY"]
    binding.qwenpaw = agent
print("Local workspace initialized.", len(Base.metadata.tables), "tables")
