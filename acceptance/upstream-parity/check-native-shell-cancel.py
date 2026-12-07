"""Deterministically cancel after a real child starts, before its wait phase."""
import asyncio,json,sys,tempfile
from pathlib import Path

async def probe(patched):
    from qwenpaw.agents.tools import shell
    if patched:
        from shell_cancellation import apply
        apply()
    original = shell.run_sync_io
    async def interrupted(func,*args,**kwargs):
        if getattr(func,"__name__","")=="close_writers":
            raise asyncio.CancelledError()
        return await original(func,*args,**kwargs)
    with tempfile.TemporaryDirectory(prefix="alan-shell-cancel-") as temp:
        target=Path(temp)/"delayed.txt"
        shell.run_sync_io=interrupted
        try:
            command = sys.executable + " -c \"import time,pathlib;time.sleep(2);pathlib.Path('delayed.txt').write_text('unexpected')\""
            try:
                await shell._execute_posix_host(command,temp,10,{},None)
            except asyncio.CancelledError:
                pass
        finally:
            shell.run_sync_io=original
        await asyncio.sleep(3)
        result={"patched":patched,"delayedFileExists":target.exists()}
        print(json.dumps(result))
        assert target.exists() is not patched, "Cancellation did not match the expected real subprocess outcome"
    # Reproduce a reaped shell with an owned descendant still alive: no PID
    # lookup is possible, but its process group is still ours to terminate.
    with tempfile.TemporaryDirectory(prefix="alan-shell-group-") as temp:
        command = sys.executable + " -c \"import time,pathlib;time.sleep(2);pathlib.Path('delayed.txt').write_text('unexpected')\" &"
        process = await asyncio.create_subprocess_exec('/bin/sh','-c',command,cwd=temp,start_new_session=True,stdout=asyncio.subprocess.DEVNULL,stderr=asyncio.subprocess.DEVNULL)
        await process.wait()
        await shell._cleanup_proc(process)
        await asyncio.sleep(3)
        exists=(Path(temp)/'delayed.txt').exists()
        print(json.dumps({'patched':patched,'orphanedDescendantWroteFile':exists}))
        assert exists is not patched

asyncio.run(probe("--patch" in sys.argv))
