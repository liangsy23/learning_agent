"""PowerPoint fallback for the loopback dev server when soffice is unavailable."""
import asyncio
from functools import lru_cache
from io import BytesIO
import os
from pathlib import Path
import shutil
import subprocess
from zipfile import BadZipFile, ZipFile

from deeptutor.services import office_preview as office

worker = Path(__file__).with_suffix(".cjs")
directory = Path(os.environ["DEEPTUTOR_HOME"]) / "office-wasm"
slot = asyncio.Lock()


@lru_cache(maxsize=2)
def convert(data, suffix):
    env = {k: os.environ[k] for k in ("WINDIR", "SYSTEMROOT", "TEMP", "TMP") if k in os.environ}
    fonts = Path(env["WINDIR"]) / "Fonts"
    try:
        result = subprocess.run(
            [shutil.which("node") or "node", "--permission", "--allow-worker",
             f"--allow-fs-read={directory}", f"--allow-fs-read={worker}",
             f"--allow-fs-read={fonts}", worker, suffix[1:]],
            input=data, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            cwd=directory, env=env, timeout=office.CONVERSION_TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired as exc:
        raise office.OfficePreviewTimeout("Slide conversion timed out") from exc
    except OSError as exc:
        raise office.OfficePreviewUnavailable("Run python dev/local.py --install") from exc
    if (result.returncode or not result.stdout.startswith(b"%PDF-")
            or len(result.stdout) > office.MAX_PREVIEW_PDF_BYTES):
        raise office.OfficePreviewConversionFailed("Unable to render PowerPoint")
    return result.stdout


async def render(data, filename, cache_dir):
    suffix = Path(filename).suffix.lower()
    if not data or len(data) > office.MAX_OFFICE_BYTES:
        raise office.OfficePreviewInvalid("Invalid slide size")
    if suffix == ".pptx":
        try:
            with ZipFile(BytesIO(data)) as archive:
                entries = archive.infolist()
                if (len(entries) > 10000 or sum(e.file_size for e in entries) > 200 * 1024**2
                        or "ppt/presentation.xml" not in archive.namelist()):
                    raise office.OfficePreviewInvalid("Invalid presentation package")
        except BadZipFile as exc:
            raise office.OfficePreviewInvalid("Invalid PPTX") from exc
    elif suffix != ".ppt" or not data.startswith(bytes.fromhex("d0cf11e0a1b11ae1")):
        raise office.OfficePreviewInvalid("Expected PowerPoint")
    async with slot:
        return await asyncio.to_thread(convert, data, suffix)
