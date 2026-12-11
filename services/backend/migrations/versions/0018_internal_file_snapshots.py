"""Hide verified old native maintenance snapshots without deleting user files."""
import json
from uuid import NAMESPACE_URL, uuid5

from alembic import op
import sqlalchemy as sa

revision = "0018"
down_revision = "0017"


def upgrade():
    op.add_column("assets", sa.Column("internal_snapshot", sa.Boolean(), nullable=False, server_default=sa.false()))
    db = op.get_bind()
    # A name alone proves nothing. Recompute the immutable source snapshot UUID
    # using the original owner, native session, relative path and content hash.
    rows = db.execute(sa.text("""SELECT c.owner, s.origin, s.session_id, m.data -> 'files' AS files,
      m.data ->> 'schedule_id' AS job
      FROM agent_messages m JOIN agent_conversations c ON c.id=m.conversation_id
      JOIN agent_native_sessions s ON s.conversation_id=c.id AND s.engine='qwenpaw'
      WHERE json_typeof(m.data -> 'files')='array'""")).mappings()
    from learning.agent_native import qwenpaw_cron_session
    system_names = {"agents.md", "bootstrap.md", "heartbeat.md", "identity.md", "learning.md",
                    "memory.md", "profile.md", "soul.md", "tools.md", "user.md"}
    for row in rows:
        session = qwenpaw_cron_session(row.session_id, row.job) if row.job else row.session_id
        for file in row.files:
            name, checksum = file.get("name"), file.get("sha256")
            if not name or not checksum or "/" in name:
                continue
            paths = [name] if name.lower() in system_names else []
            paths.extend(folder + "/" + name for folder in ("memory", "digest", "mem_metadata", "mem_session", "mem_agent", ".reme"))
            for path in paths:
                identity = [row.owner, row.origin, session, path, checksum]
                if str(uuid5(NAMESPACE_URL, json.dumps(identity))) == file.get("id"):
                    db.execute(sa.text("UPDATE assets SET internal_snapshot=true WHERE owner=:owner AND id=:id"),
                               {"owner": row.owner, "id": file["id"]})
                    break


def downgrade():
    op.drop_column("assets", "internal_snapshot")
