"""Resolve a native direct child to an already owned root conversation."""
import httpx


def qwenpaw_child_reference(references, body):
    if body.channel != "console":
        return None
    # The callback ticket selected the owner, and the caller already filtered
    # these references through the current binding/import grants. No origin or
    # claimed parent is accepted from a model's tool arguments.
    for origin in dict.fromkeys(ref["origin"] for ref in references):
        try:
            with httpx.Client(base_url=origin, headers={"X-Agent-Id": body.agent_id}, trust_env=False, timeout=8) as client:
                response = client.get("/api/chats")
                response.raise_for_status()
                rows = response.json()
            if not isinstance(rows, list):
                continue
            children = [row for row in rows if isinstance(row, dict) and
                row.get("session_id") == body.session_id and row.get("user_id") == body.user_id and
                row.get("channel") == body.channel and row.get("source") == "subagent"]
            if len(children) != 1:
                continue
            child = children[0]
            root = child.get("root_session_id")
            # Nested/forked/cron descendants require their own verification;
            # this first integration covers native workers directly dispatched
            # by an owned interactive root, including batch and foreground.
            if not root or root == body.session_id or child.get("parent_session_id") != root:
                continue
            for ref in references:
                if ref["origin"] != origin or ref["session_id"] != root:
                    continue
                parents = [row for row in rows if isinstance(row, dict) and
                    row.get("session_id") == root and row.get("user_id") == ref["user_id"] and
                    row.get("channel") == "console"]
                if len(parents) != 1:
                    continue
                if child.get("parent_chat_id") and child["parent_chat_id"] != parents[0].get("id"):
                    continue
                return ref
        except (httpx.HTTPError, ValueError):
            continue
    return None
