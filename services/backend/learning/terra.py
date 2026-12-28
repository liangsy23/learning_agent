"""Per-account routing. Do not substitute credentials on an arbitrary vision URL."""
import ipaddress
import os
from pathlib import Path

from fastapi import HTTPException
import httpx

MODEL = "gpt-6.1-terra"


def enabled(owner):
    return bool(owner) and str(owner) in os.getenv("ALAN_TERRA_USERS", "").split(",")


def structured_owner(identity, session):
    """Keep exam/review conversations isolated, route billing to their student."""
    for prefix, namespace in (("exam-author-", "alan-internal-exam-"),
                              ("study-check-", "alan-internal-study-check-"),
                              ("transfer-review-", "alan-internal-transfer-review-")):
        if str(session).startswith(namespace) and str(identity).startswith(prefix):
            return identity[len(prefix):]
    return identity


def target(owner):
    if not enabled(owner):
        return None
    try:
        root = httpx.URL(os.environ["ALAN_TERRA_BASE_URL"])
        token = Path(os.environ["ALAN_TERRA_TOKEN_FILE"]).read_text("utf-8").strip()
        address = ipaddress.ip_address(root.host)
        # Only a designated intrahost Docker bridge (or loopback) may carry
        # the scoped gateway token. Never send the OpenAI credential here.
        if (root.scheme != "http" or root.userinfo or root.query or root.fragment
                or root.path not in ("", "/", "/v1", "/v1/") or not root.port
                or not any(address in ipaddress.ip_network(net) for net in
                           ("127.0.0.0/8", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "::1/128"))
                or len(token) < 32):
            raise ValueError
        return root.copy_with(path="/v1/chat/completions"), MODEL, token
    except (ValueError, OSError, httpx.InvalidURL, KeyError):
        raise HTTPException(503, "阿蓝的 GPT 服务配置不可用，请稍后再试。") from None
