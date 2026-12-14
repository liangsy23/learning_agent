"""One isolated lane for legacy PowerPoint imports; normal previews keep their own deadline."""
import asyncio
import os
from pathlib import Path
import shutil
import signal
import subprocess
import tempfile

from fastapi import HTTPException, Request, Response

# These match the upstream upload limit and the backend's persistent preview limit.
MAX_INPUT = 25 * 1024 * 1024
MAX_PDF = 48 * 1024 * 1024
POWERPOINT = bytes.fromhex("d0cf11e0a1b11ae1")
TIMEOUT = 600
_slot = asyncio.Lock()


def _convert(contents: bytes) -> bytes:
    executable = shutil.which("soffice")
    if not executable:
        raise HTTPException(503, "Office converter unavailable")
    # The name, profile and output location are always generated here. In
    # particular, the original name never becomes a local path or a CLI flag.
    with tempfile.TemporaryDirectory(prefix="alan-legacy-") as temp:
        work = Path(temp)
        source = work / "lecture.ppt"
        source.write_bytes(contents)
        pdf = work / "lecture.pdf"
        # Keep even hidden slides in the PDF to preserve the student's numbers.
        export = 'pdf:impress_pdf_Export:{"ExportHiddenSlides":{"type":"boolean","value":"true"}}'
        process = subprocess.Popen([executable, "-env:UserInstallation=" + (work / "profile").as_uri(),
            "--headless", "--norestore", "--convert-to", export, "--outdir", temp, str(source)],
            cwd=temp, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, start_new_session=True)
        try:
            process.wait(timeout=TIMEOUT)
        except subprocess.TimeoutExpired as error:
            # The launcher forks soffice.bin on Linux. Keep the long conversion
            # out of the interactive preview pool and reap its process group.
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.wait()
            raise HTTPException(504, "Legacy presentation conversion timed out") from error
        if process.returncode or not pdf.is_file() or pdf.is_symlink() or pdf.stat().st_size > MAX_PDF:
            raise HTTPException(422, "Cannot render a bounded presentation")
        data = pdf.read_bytes()
        if not data.startswith(b"%PDF-"):
            raise HTTPException(422, "Invalid preview")
        return data


async def render(request: Request):
    """Caller verifies the private bridge credential before consuming the body."""
    if _slot.locked():
        raise HTTPException(429, "Another legacy presentation is in progress")
    async with _slot:
        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > MAX_INPUT:
                raise HTTPException(413, "Presentation too large")
            body.extend(chunk)
        if not body.startswith(POWERPOINT):
            raise HTTPException(415, "Expected a binary presentation")
        task = asyncio.create_task(asyncio.to_thread(_convert, bytes(body)))
        try:
            result = await asyncio.shield(task)
        except asyncio.CancelledError:
            # A client disconnect must not let the next upload start unbounded
            # duplicate work while the first converter is still running.
            await asyncio.gather(task, return_exceptions=True)
            raise
        return Response(result, media_type="application/pdf", headers={"Cache-Control": "no-store"})
