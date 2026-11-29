"""Local operator CLI. User passwords and runtime tickets are never CLI arguments."""

import argparse
import getpass
import os
from urllib.parse import urlsplit

from sqlalchemy import select
from .auth import digest, hasher
from .db import Binding, User, sessions


def service_url(value):
    u = urlsplit(value)
    if (
        u.scheme not in {"http", "https"}
        or not u.hostname
        or u.username
        or u.password
        or u.path not in {"", "/"}
        or u.query
        or u.fragment
    ):
        raise argparse.ArgumentTypeError("expected service origin")
    return value.rstrip("/")


def main():
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="action", required=True)
    sub.add_parser("create-user").add_argument("name")
    bind = sub.add_parser("bind")
    bind.add_argument("name")
    bind.add_argument("qwenpaw", type=service_url)
    bind.add_argument("deeptutor", type=service_url)
    args = p.parse_args()
    with sessions.begin() as db:
        user = db.scalar(select(User).where(User.name == args.name))
        if args.action == "create-user":
            if user or not 1 <= len(args.name.strip()) <= 80:
                p.error("invalid or existing account")
            password = os.environ.get("ACCOUNT_PASSWORD") or getpass.getpass(
                "Password: "
            )
            if len(password) < 10:
                p.error("password must contain at least 10 characters")
            user = User(name=args.name, password_hash=hasher.hash(password))
            db.add(user)
        else:
            if not user:
                p.error("unknown account")
            ticket = os.environ.get("TOOL_TICKET") or getpass.getpass(
                "Runtime ticket: "
            )
            if len(ticket) < 32:
                p.error("use a random ticket of at least 32 characters")
            db.merge(
                Binding(
                    owner=user.id,
                    qwenpaw=args.qwenpaw,
                    deeptutor=args.deeptutor,
                    tool_digest=digest(ticket),
                )
            )
        db.flush()
        print(user.id)


if __name__ == "__main__":
    main()
