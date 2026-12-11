"""Capture real native file writes as immutable, owned library snapshots."""
import hashlib
import json
import os
import re
from pathlib import Path, PurePosixPath
from urllib.parse import quote
from uuid import NAMESPACE_URL, uuid4, uuid5

from sqlalchemy.dialects.postgresql import insert

from .db import Asset, sessions
from .agent_native import message_metadata

LIMIT = 64 * 1024 * 1024
SYSTEM_DOCUMENTS = {"agents.md", "bootstrap.md", "heartbeat.md", "identity.md", "learning.md",
                    "memory.md", "profile.md", "soul.md", "tools.md", "user.md"}


def runtime_document(relative):
    path = PurePosixPath(relative.lower())
    return (len(path.parts) == 1 and path.name in SYSTEM_DOCUMENTS
            or path.parts and path.parts[0] in {"memory", "digest", "mem_metadata", "mem_session", "mem_agent", ".reme"})


def visible_files(data, hidden):
    files = data.get("files", [])
    if not files or not hidden:
        return data
    return {**data, "files": [f for f in files if f.get("id") not in hidden]}


def hidden_snapshot_ids(db, owner):
    from sqlalchemy import select
    return set(db.scalars(select(Asset.id).where(Asset.owner == owner, Asset.internal_snapshot.is_(True))))


def causal_rows(detail, client_id=None):
    rows = detail.get("messages", [])
    users = [m for m in rows if m.get("type") == "message" and m.get("role") == "user"]
    if client_id:
        users = [m for m in users if message_metadata(m).get("alan_turn_id") == client_id
                 or message_metadata(m).get("qwenpaw_client_message_id") == client_id]
    if not users:
        return []
    user = users[-1]
    identities = {user.get("id"), (user.get("metadata") or {}).get("original_id")}
    return [m for m in rows if (m.get("metadata") or {}).get("after_user_message_id") in identities]


def written_paths(detail, client_id=None):
    calls, successful = {}, set()
    for message in causal_rows(detail, client_id):
        for content in message.get("content") or []:
            data = content.get("data") or {}
            if not isinstance(data, dict) or data.get("name") not in ("write_file", "edit_file"):
                continue
            if message.get("type") == "plugin_call":
                args = data.get("arguments") or {}
                try:
                    args = json.loads(args) if isinstance(args, str) else args
                except (ValueError, TypeError):
                    continue
                if isinstance(args, dict) and isinstance(args.get("file_path"), str):
                    calls[data.get("call_id")] = args["file_path"]
            elif message.get("type") == "plugin_call_output" and data.get("state") == "success":
                successful.add(data.get("call_id"))
    return list(dict.fromkeys(path for key, path in calls.items() if key in successful))


def foreground_children(detail, client_id=None):
    """Match finished foreground spawn receipts to the current causal turn."""
    calls, results = {}, {}
    for message in causal_rows(detail, client_id):
        for content in message.get("content") or []:
            data = content.get("data") or {}
            if not isinstance(data, dict) or data.get("name") != "spawn_subagent":
                continue
            if message.get("type") == "plugin_call":
                args = data.get("arguments") or {}
                try:
                    args = json.loads(args) if isinstance(args, str) else args
                except (ValueError, TypeError):
                    continue
                if (isinstance(args, dict) and args.get("task")
                        and not args.get("batch")
                        and args.get("fork", False) in (False, "false", "0", None)
                        and args.get("background", False) in (False, "false", "0", None)):
                    calls[data.get("call_id")] = True
            elif message.get("type") == "plugin_call_output" and data.get("state") == "success":
                # Only the native foreground wrapper's prefix qualifies, never
                # session names quoted inside the child's response or prose.
                match = re.match(r"^\[SESSION: (sub-[a-zA-Z0-9-]+)\]\r?\n\r?\n", str(data.get("output", "")))
                if match:
                    results[data.get("call_id")] = match[1]
    return list(dict.fromkeys(session for key, session in results.items() if key in calls))


async def written_sources(adapter, detail, client_id=None):
    sources = [(adapter.ref["session_id"], path) for path in written_paths(detail, client_id)]
    candidates = foreground_children(detail, client_id)
    if not candidates:
        return sources
    rows = await adapter.request("GET", "/api/chats")
    for session in candidates[:10]:
        children = [row for row in rows if row.get("session_id") == session]
        if len(children) != 1:
            continue
        child = children[0]
        if (child.get("source") != "subagent" or child.get("channel") != "console"
                or child.get("root_session_id") != adapter.ref["session_id"]
                or child.get("parent_session_id") != adapter.ref["session_id"]):
            continue
        child_detail = await adapter.request("GET", "/api/chats/" + quote(child["id"], safe=""))
        sources.extend((session, path) for path in written_paths(child_detail))
    return list(dict.fromkeys(sources))


def workspace_relative(path, root):
    # Normalize separators, but never remove parent traversal or infer a root
    # from model-written tool arguments. The root comes from the native API.
    value, base = path.replace("\\", "/"), root.replace("\\", "/").rstrip("/")
    if value.startswith(base + "/"):
        value = value[len(base) + 1:]
    elif value.startswith("/") or ":" in value:
        return None
    parts = PurePosixPath(value).parts
    if not parts or any(p in ("..", ".") for p in parts) or any(ord(c) < 32 for c in value):
        return None
    return "/".join(parts)


def save_snapshot(owner, origin, native_session, relative, body):
    digest = hashlib.sha256(body).hexdigest()
    key = str(uuid5(NAMESPACE_URL, json.dumps([owner, origin, native_session, relative, digest])))
    name = PurePosixPath(relative).name[:240]
    root = Path(os.environ["FILE_ROOT"])
    root.mkdir(parents=True, exist_ok=True)
    staged = root / (".agent-" + uuid4().hex + ".part")
    try:
        with sessions.begin() as db:
            db.execute(insert(Asset).values(id=key, owner=owner, name=name, size=len(body), course_id=None, lesson_id=None).on_conflict_do_nothing())
            if not (root / key).exists():
                staged.write_bytes(body)
                staged.replace(root / key)
    finally:
        staged.unlink(missing_ok=True)
    return {"id": key, "name": name, "size": len(body), "sha256": digest}


async def capture_files(adapter, owner, detail, client_id=None):
    sources = await written_sources(adapter, detail or {}, client_id)
    if not sources:
        return []
    metadata = await adapter.request("GET", "/api/workspace/files")
    roots = {str(PurePosixPath(item["path"].replace("\\", "/")).parent)
             for item in metadata if item.get("filename") in ("AGENTS.md", "LEARNING.md", "PROFILE.md") and item.get("path")}
    if len(roots) != 1:
        return []
    output = []
    for native_session, path in sources[:20]:
        relative = workspace_relative(path, next(iter(roots)))
        if not relative or runtime_document(relative):
            continue
        async with adapter.http.stream("GET", "/api/workspace/file-download", params={"path": relative, "root": "workspace"}) as response:
            response.raise_for_status()
            size = response.headers.get("content-length", "")
            if size.isdecimal() and int(size) > LIMIT:
                continue
            body = bytearray()
            async for chunk in response.aiter_bytes():
                body.extend(chunk)
                if len(body) > LIMIT:
                    break
            if len(body) > LIMIT:
                continue
        output.append(save_snapshot(owner, adapter.ref["origin"], native_session, relative, body))
    return output
