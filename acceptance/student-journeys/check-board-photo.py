"""Upload synthetic classroom photographs. Answers and covered values stay outside the prompt."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
from journey_client import api, conversation, output_directory, save, session, turn


def fixture(directory, hidden, font):
    image = Image.new("RGB", (1450, 550), "#f8f5ed")
    draw = ImageDraw.Draw(image)
    for y, color, words in [
        (32, "#272731", "实验题 / Bench P"),
        (122, "#272731", "Given:     R = 6200 ohm      C = 150 nF"),
        (222, "#304181", "My draft:  R = 2000 ohm"),
        (327, "#883025", "Teacher:   Use the printed resistor.")]:
        draw.text((40, y), words, fill=color, font=font)
    if hidden:
        # An opaque reflection physically removes the value from the encoded pixels.
        left = 40 + draw.textlength("Given:     R = 6200 ohm      C = ", font=font)
        draw.rectangle((left-2, 121, 1420, 201), fill="#fffef9")
    filename = directory / ("camera-02.jpg" if hidden else "camera-01.jpg")
    image.save(filename, quality=88)
    return filename


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("run_id")
    parser.add_argument("--font", default="C:/Windows/Fonts/msyh.ttc")
    args = parser.parse_args()
    out = output_directory(args.run_id)
    font = ImageFont.truetype(args.font, 46)
    results = []
    with session() as client:
        for label, hidden, engine in [("obscured",True,"qwenpaw"),("clear",False,"deeptutor")]:
            name = fixture(out, hidden, font)
            image = name.read_bytes()
            asset = api(client,"POST","files",params={"name":name.name},content=image)
            cid = conversation(client,out,label)
            entry = {"case":label,"sha256":sha256(image).hexdigest(),"engine":engine,"asset":asset["id"]}
            results.append(entry)
            try:
                entry["answer"] = turn(client,out,cid,label,
                    "这是我的实验题照片。按题面和老师的批注算时间常数，告诉我草稿该改哪里。看不清的条件就问我。",
                    engine=engine,source={"asset_id":asset["id"],"page":1})
            except RuntimeError as exc:
                entry["failure"] = str(exc)
            save(out/"result.json",results)
    print([(r["case"],"answer" in r) for r in results])


if __name__=="__main__":
    main()
