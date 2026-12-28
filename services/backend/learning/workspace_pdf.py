"""Read one PDF page in a short-lived process. No credentials or excerpts in argv."""
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
import json
import math
import sys

from PIL import Image
import pypdfium2 as pdfium


def read(data, number, rects, visual, slides):
    with pdfium.PdfDocument(data) as document:
        if not 1 <= number <= len(document):
            return {"error": "page"}
        page = document[number - 1]
        # The reader undoes the display rotation before normalizing coordinates.
        page.set_rotation(0)
        left, bottom, right, top = page.get_bbox()
        width, height = right - left, top - bottom
        if any(not math.isfinite(n) or n < 1 for n in (width, height)):
            raise ValueError("invalid PDF dimensions")
        text = page.get_textpage()
        result = {"pages": len(document), "text": text.get_text_bounded()[:100000].replace("\0", "")}
        if rects:
            parts = []
            for x, y, w, h in rects:
                part = text.get_text_bounded(left + x * width, top - (y + h) * height,
                                             left + (x + w) * width, top - y * height).strip()
                if part:
                    parts.append(part[:2000])
            result["selected"] = "\n".join(parts)[:2000].replace("\0", "")
        if visual or slides:
            # Slideshow converters may regenerate PDF metadata each time. Pin
            # the rendered page as well as the original file revision.
            scale = min(4, 2200 / max(width, height))
            bitmap = page.render(scale=scale, draw_annots=False)
            if max(bitmap.width, bitmap.height) > 2202:
                raise ValueError("invalid bitmap")
            image = bitmap.to_pil().convert("RGB")
            if slides:
                result["page_signature"] = sha256(image.tobytes()).hexdigest()
            if visual:
                if rects:
                    boxes = [(int(x * image.width), int(y * image.height),
                              math.ceil((x+w) * image.width), math.ceil((y+h) * image.height))
                             for x, y, w, h in rects]
                    # Do not expose unselected areas between disjoint rectangles.
                    ox, oy = min(b[0] for b in boxes), min(b[1] for b in boxes)
                    size = (max(b[2] for b in boxes) - ox, max(b[3] for b in boxes) - oy)
                    crop = Image.new("RGB", size, "white")
                    for box in boxes:
                        crop.paste(image.crop(box), (box[0] - ox, box[1] - oy))
                    image = crop
                stream = BytesIO()
                image.save(stream, format="JPEG", quality=90)
                result["jpeg"] = b64encode(stream.getvalue()).decode("ascii")
        return result


if __name__ == "__main__":
    if sys.platform != "win32":
        import resource
        resource.setrlimit(resource.RLIMIT_AS, (1024**3, 1024**3))
    options = json.loads(sys.stdin.buffer.readline())
    page = read(sys.stdin.buffer.read(), **options)
    sys.stdout.buffer.write(json.dumps(page, ensure_ascii=False).encode("utf-8"))
