"""Render one visible PDF page in an isolated process, without a shared PDFium handle."""
import math
import sys


def _png(width, height, pixels, stride):
    """PNG truecolor from PDFium's RGB rows, omitting stride padding."""
    import struct
    import zlib

    def chunk(tag, payload):
        return (struct.pack(">I", len(payload)) + tag + payload
                + struct.pack(">I", zlib.crc32(tag + payload)))

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    scanlines = b"".join(b"\0" + pixels[i:i + width * 3] for i in range(0, height * stride, stride))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) +
            chunk(b"IDAT", zlib.compress(scanlines, 3)) + chunk(b"IEND", b""))


def render(path, page, *, preview=False):
    import pypdfium2

    if path == "-":
        path = sys.stdin.buffer.read()
    with pypdfium2.PdfDocument(path) as pdf:
        if not 1 <= page <= len(pdf):
            raise ValueError("page out of range")
        sheet = pdf[page-1]
        width, height = sheet.get_size()
        if any(not math.isfinite(x) or x < 1 for x in (width, height)):
            raise ValueError("invalid page size")
        longest = 1200 if preview else 2350
        scale = min(3.5, longest / max(width, height))
        bitmap = sheet.render(scale=scale, grayscale=not preview, rev_byteorder=preview, draw_annots=False)
        if bitmap.n_channels != (3 if preview else 1) or max(bitmap.width, bitmap.height) > longest + 2:
            raise ValueError("unexpected bitmap")
        pixels = bytes(bitmap.buffer)
        if preview:
            return _png(bitmap.width, bitmap.height, pixels, bitmap.stride)
        # Binary PGM is supported directly by Tesseract. Drop the row padding.
        data = b"".join(pixels[i:i+bitmap.width] for i in range(0, len(pixels), bitmap.stride))
        return f"P5\n{bitmap.width} {bitmap.height}\n255\n".encode("ascii") + data


if __name__ == "__main__":
    if sys.platform != "win32":
        import resource
        resource.setrlimit(resource.RLIMIT_AS, (1024**3, 1024**3))
    sys.stdout.buffer.write(render(sys.argv[1], int(sys.argv[2]), preview="--preview" in sys.argv[3:]))
