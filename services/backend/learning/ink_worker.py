"""Isolated entry point for a single bounded math check, with no app/database imports."""

import json
import re
import sys
from pathlib import Path


def main():
    if sys.platform.startswith("linux"):
        import resource

        resource.setrlimit(resource.RLIMIT_CPU, (5, 5))
        memory = 512 * 1024 * 1024
        resource.setrlimit(resource.RLIMIT_AS, (memory, memory))
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    kind, problem, answers = json.loads(sys.stdin.buffer.read(32768))
    if kind in ("derivative", "limit", "integral", "definite"):
        from learning.ink_calculus import check
    else:
        from learning.ink_algebra import check
    try:
        response = check(kind, problem, answers)
    except ValueError as exc:
        # Only surface the checker's short, localized guidance, never library errors.
        if not re.search(r"[\u4e00-\u9fff]", str(exc)) or len(str(exc)) > 180:
            raise
        response = {"error": str(exc)}
    sys.stdout.buffer.write(json.dumps(response).encode("ascii"))


if __name__ == "__main__":
    main()
