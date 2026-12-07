"""Narrow runtime fix for the verified QwenPaw POSIX shell cancellation gap.

Upstream 0853f0c / 2.3.1b2 cleans the process in the wait phase, but a
cancellation between spawn and that wait leaves the child alive. Keep an
outer cleanup guard too, in the dedicated integration image. The desktop app
and original source checkout are never changed.
"""
import hashlib
import inspect
from pathlib import Path


def apply(install=False):
    from qwenpaw.agents.tools import shell
    marker = "    # alan: cleanup children even when cancellation precedes proc.wait\n"
    source = inspect.getsource(shell._execute_posix_host)
    cleanup_source = inspect.getsource(shell._cleanup_proc)
    group_marker = "pgid = proc.pid  # alan: the owned process is its group leader"
    if (marker in source and group_marker in cleanup_source) or getattr(shell._execute_posix_host, "alan_cleanup_v1", False):
        return
    original = Path(shell.__file__).read_bytes()
    digest = hashlib.sha256(original).hexdigest()
    expected = "086ebebc48f06da7659b124ebf000aa7c7e108d12630613e344c1a77713878fd"
    if digest != expected:
        raise RuntimeError("QwenPaw shell source changed; review the 阿蓝 cancellation integration before enabling native host tools")
    old_source = source
    old_cleanup = cleanup_source
    if cleanup_source.count("pgid = os.getpgid(proc.pid)") != 1:
        raise RuntimeError("QwenPaw process-group cleanup source changed")
    # start_new_session=True makes this child its own process-group leader.
    # A guard may already have reaped the shell; looking up its PID then loses
    # the still-running descendants. Keep the owned group identity instead.
    cleanup_source = cleanup_source.replace("pgid = os.getpgid(proc.pid)", group_marker)
    declaration = "    outputs: _PosixTempOutputs | None = None\n"
    cleanup = "    finally:\n        if outputs is not None:\n            await run_sync_io(outputs.cleanup)\n"
    if source.count(declaration) != 1 or source.count(cleanup) != 1:
        raise RuntimeError("QwenPaw shell cancellation patch did not match the verified source")
    source = source.replace(declaration, declaration + marker + "    proc = None\n")
    source = source.replace(cleanup, "    finally:\n        if proc is not None and proc.returncode is None:\n            await asyncio.shield(_cleanup_proc(proc))\n        if outputs is not None:\n            await run_sync_io(outputs.cleanup)\n")
    if install:
        text = original.decode("utf8").replace("\r\n", "\n")
        if text.count(old_source) != 1 or text.count(old_cleanup) != 1:
            raise RuntimeError("QwenPaw source could not be uniquely replaced")
        Path(shell.__file__).write_text(text.replace(old_source, source, 1).replace(old_cleanup, cleanup_source, 1), encoding="utf8")
        return
    exec(compile(cleanup_source, shell.__file__ + ":alan-cancellation", "exec"), shell.__dict__)
    exec(compile(source, shell.__file__ + ":alan-cancellation", "exec"), shell.__dict__)
    shell._execute_posix_host.alan_cleanup_v1 = True


def prevent_cancelled_replay(install=False):
    """Stop may wake the acting loop before the producer task is cancelled.

    Reuse the coordinator's cancellation result for that same causal call,
    rather than spawning its side effects again with a fresh cancel event.
    The existing completed cache supplies the bounded cancellation tombstone.
    """
    from qwenpaw.tool_calls import _coordinator as module
    marker = "        # alan: cancelled causal calls must never execute again\n"
    old = inspect.getsource(module.ToolCoordinator.execute)
    if marker in old:
        return
    original = Path(module.__file__).read_bytes()
    expected = "3ca5d381e688673a19a9325c4ed4389c3c906443a0cce29cb0aa44c547680b7e"
    if hashlib.sha256(original).hexdigest() != expected:
        raise RuntimeError("QwenPaw coordinator source changed; review cancelled-call replay protection")
    anchor = "        entry = self._create_entry(\n"
    if old.count(anchor) != 1:
        raise RuntimeError("QwenPaw coordinator cancellation patch did not match")
    guard = marker + '''        previous = self.get(tool_call.id)
        if (previous is not None and previous.ctx.session_id == session_id
                and previous.ctx.agent_id == agent_id
                and previous.ctx.cancel_event.is_set()):
            yield self._cancel_response(previous.ctx)
            return
'''
    new = old.replace(anchor, guard + anchor, 1)
    if install:
        text = original.decode("utf8").replace("\r\n", "\n")
        if text.count(old) != 1:
            raise RuntimeError("QwenPaw coordinator source could not be uniquely replaced")
        Path(module.__file__).write_text(text.replace(old, new, 1), encoding="utf8")
    else:
        import textwrap
        scope = {}
        exec(compile(textwrap.dedent(new), module.__file__ + ":alan-cancellation", "exec"), module.__dict__, scope)
        module.ToolCoordinator.execute = scope["execute"]


if __name__ == "__main__":
    apply(install=True)
    prevent_cancelled_replay(install=True)
