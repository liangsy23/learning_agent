"""Read one PDF page in a short-lived process. No credentials or excerpts in argv."""
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
import json
import math
import sys

from PIL import Image, ImageDraw
import pypdfium2 as pdfium


def annotate(image, ink):
    if not ink:
        return image
    layer = Image.new("RGBA", image.size)
    draw = ImageDraw.Draw(layer)
    for line in ink:
        points = [(round(x * image.width), round(y * image.height)) for x, y in line["points"]]
        color = (0, 0, 0, 0) if line["tool"] == "erase" else line["color"]
        w = max(2, round(line["width"] * image.width))
        if line["tool"] == "arrow":
            x, y = points[0]
            u, v = points[-1]
            angle = math.atan2(v-y, u-x)
            points = [(x,y), (u,v)]
            for a in (angle+.48, angle-.48):
                draw.line([(u,v), (u-image.width*.017*math.cos(a), v-image.width*.017*math.sin(a))],
                          fill=color, width=w)
        if len(points) > 1:
            draw.line(points, fill=color, width=w, joint="curve")
        for x,y in (points[0],points[-1]):
            draw.ellipse((x-w/2,y-w/2,x+w/2,y+w/2), fill=color)
    image.paste(layer, mask=layer.getchannel("A"))
    return image


def framed_page(image, box, ink):
    """Show exactly one page twice, at reading and detail scales."""
    image = annotate(image, ink)
    left, top, right, bottom = box
    width, height = image.size
    # Let a selection near an endpoint include the graph legend, not a tiny
    # unlabelled dot. Keep the actual rectangle's position visually explicit.
    w = min(width, max(width*.47, 1.8*(right-left)))
    h = min(height, max(height*.32, 1.8*(bottom-top)))
    x = max(0, min(width-w, (left+right-w)/2))
    y = max(0, min(height-h, (top+bottom-h)/2))
    frame = (max(0,left-4), max(0,top-4), min(width-1,right+4), min(height-1,bottom+4))
    ImageDraw.Draw(image).rectangle(frame, outline="#db1683", width=max(3,round(width*.002)))
    close = image.crop((int(x), int(y), math.ceil(x+w), math.ceil(y+h)))
    image.thumbnail((1060,1420),Image.Resampling.LANCZOS)
    close.thumbnail((990,1380),Image.Resampling.LANCZOS)
    both = Image.new("RGB",(image.width+close.width+12,max(image.height,close.height)),"#f1f4fb")
    both.paste(image,(0,0))
    both.paste(close,(image.width+12,(both.height-close.height)//2))
    return both


def original_rect(rect, rotation):
    x, y, w, h = rect
    # Android renders the rotated page. PDF.js can invert its own viewport.
    return {90: [y, 1-x-w, h, w], 180: [1-x-w, 1-y-h, w, h],
            270: [1-y-h, x, h, w]}.get(rotation, rect)


def glyph_region(text, phrase, left, top, width, height):
    n=text.count_chars()
    if not 0<n<=50000:
        return None
    raw=text.get_text_range(0,n)
    # Additional/removed control characters can change the character index.
    # Avoid pointing at the wrong formula in that case.
    if len(raw)!=n:
        return None
    positions=[i for i,c in enumerate(raw) if not c.isspace()]
    needle="".join(phrase.split()).lower()
    compact="".join(raw[i] for i in positions).lower()
    if not needle or len(compact)!=len(positions) or compact.count(needle)!=1:
        return None
    at=compact.index(needle)
    boxes=[text.get_charbox(i) for i in positions[at:at+len(needle)]]
    x0,y0,x1,y1=zip(*boxes)
    x=max(0,(min(x0)-left)/width-.006)
    y=max(0,(top-max(y1))/height-.006)
    w=min(1,(max(x1)-left)/width+.006)-x
    h=min(1,(top-min(y0))/height+.006)-y
    if w>.002 and h>.002 and w*h<.7:
        return [x,y,w,h]


def read(data, number, rects, visual, slides, page_context=False, ink=(), display_space=False, needle=""):
    with pdfium.PdfDocument(data) as document:
        if not 1 <= number <= len(document):
            return {"error": "page"}
        page = document[number - 1]
        rotation = page.get_rotation()
        if display_space:
            rects = [original_rect(r, rotation) for r in rects]
        page.set_rotation(0)
        left, bottom, right, top = page.get_bbox()
        width, height = right - left, top - bottom
        if any(not math.isfinite(n) or n < 1 for n in (width, height)):
            raise ValueError("invalid PDF dimensions")
        text = page.get_textpage()
        result = {"pages": len(document), "rotation": rotation, "text": text.get_text_bounded()[:100000].replace("\0", "")}
        if needle:
            result["mark"]=glyph_region(text, needle, left, top, width, height)
        if display_space:
            result.update(original_rects=rects, aspect=height/width)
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
                    if page_context and len(boxes) == 1:
                        image = framed_page(image, boxes[0], ink)
                    else:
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
