"""Deterministic, synthetic documents; never imported by the application.

Run from services/backend with PYTHONPATH=. after isolating both the database
and FILE_ROOT. A reset always creates new students. No existing student is reused.
"""

import json
import os
import secrets
import time
import wave
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from uuid import uuid4

from PIL import Image, ImageDraw
from pypdf import PdfReader, PdfWriter
from pypdf.generic import (
    ArrayObject,
    DecodedStreamObject,
    DictionaryObject,
    NameObject,
    NumberObject,
    TextStringObject,
)


def obj(**fields):
    return DictionaryObject(
        {NameObject("/" + k): NameObject("/" + v) if type(v) is str else v for k, v in fields.items()}
    )


def pdf(size, sections, offset=None, scan=None):
    """Use a standard PDF CJK encoding. The scan has no hidden text layer."""
    writer = PdfWriter()
    cid = obj(
        Registry=TextStringObject("Adobe"), Ordering=TextStringObject("GB1"), Supplement=NumberObject(4)
    )
    font = obj(Type="Font", Subtype="CIDFontType0", BaseFont="STSong-Light", CIDSystemInfo=cid)
    chinese = writer._add_object(
        obj(
            Type="Font",
            Subtype="Type0",
            BaseFont="STSong-Light",
            Encoding="UniGB-UCS2-H",
            DescendantFonts=ArrayObject([font]),
        )
    )
    for i in range(1, size + 1):
        if i == scan:
            image = Image.new("RGB", (580, 820), "white")
            pen = ImageDraw.Draw(image)
            pen.ellipse((50, 180, 530, 660), outline="#325c54", width=4)
            pen.line((50, 420, 530, 420), fill="#325c54", width=3)
            pen.text((80, 90), "Fig. 2   Smith chart   Z0=50 ohm", fill="black", font_size=22)
            raster = BytesIO()
            image.save(raster, format="PDF")
            writer.add_page(PdfReader(raster).pages[0])
            continue
        page = writer.add_blank_page(594, 842)
        page[NameObject("/Resources")] = obj(Font=obj(F1=chinese))
        text = sections.get(i, "本章资料 · 自学提纲")
        if offset is not None and i > offset:
            text = f"印页 {i - offset}\n" + text
        small = len(text) > 1000
        width = 72 if small else 30
        lines = [
            para[start : start + width] for para in text.splitlines() for start in range(0, len(para), width)
        ]
        stream = DecodedStreamObject()
        commands = ["BT /F1 7 Tf 44 780 Td 12 TL" if small else "BT /F1 16 Tf 48 770 Td 30 TL"]
        commands.extend(f"<{line.encode('utf-16be').hex()}> Tj T*" for line in lines)
        stream.set_data(("\n".join(commands) + "\nET").encode())
        page[NameObject("/Contents")] = writer._add_object(stream)
    out = BytesIO()
    writer.write(out)
    return out.getvalue()


def build_course():
    return {
        "primary": (
            "微波基础.pdf",
            pdf(
                92,
                {
                    86: "反射系数的定义。先固定参考面和参考阻抗。",
                    87: "反射系数的复平面表示。注意相位方向。",
                    88: "反射系数小结。幅值与反射功率。",
                    89: "驻波比。用反射系数模计算最大电压与最小电压的比值。",
                },
                offset=0,
            ),
        ),
        "slides": (
            "课堂讲义.pdf",
            pdf(
                43,
                {
                    11: "反射系数小结",
                    12: "史密斯圆图（又称阻抗圆图）\n图示：等电阻圆和等电抗弧。",
                    13: "史密斯圆图读出归一化阻抗\n先读等电阻圆，再看电抗弧的符号。",
                    14: "史密斯圆图读图步骤\n记录交点，注意单位。对应作业第3题。",
                    15: "驻波比",
                    41: "实验前的安全检查。" * 220 + "校准参考面只用这一个步骤。",
                },
            ),
        ),
        "supplement": (
            "电磁场应用.pdf",
            pdf(
                161,
                {
                    154: "第二章 传输线背景",
                    155: "阻抗圆图 例题一。已知图上的归一化电阻圆与电抗弧，读出归一化阻抗。\n见下页。",
                    156: "续例一。步骤一，确定电阻圆；步骤二，确认电抗弧在上半平面。例题未完。",
                    157: "续例一。电阻为0.6，电抗为+0.8，写作0.6+j0.8。例题结束。\n阻抗圆图推导：联立归一化阻抗和反射系数的关系，",
                    158: "接上页推导。消去虚部并完成平方得到等电阻圆。推导结束。",
                },
                offset=12,
                scan=152,
            ),
        ),
        "homework": (
            "本周作业.pdf",
            pdf(
                2,
                {
                    1: "第1题 画出电压。\n第2题 计算电流。",
                    2: "第3题 根据阻抗圆图读出归一化阻抗，说明虚部符号。\n第4题 计算损耗。",
                },
            ),
        ),
        "notice": ("教学通知.txt", "往年考推导。今年期末只考读图，圆图推导不要求。".encode()),
        "target": (
            "设计题.pdf",
            pdf(1, {1: "阻抗匹配。按阻抗圆图交点读出归一化阻抗，再选择串联补偿方向。参考阻抗为50欧姆。"}),
        ),
        "other": ("实验报告.pdf", pdf(9, {7: "显微镜校准。按标尺格数求样本长度。"})),
    }


def transcript(correction=False):
    lines = ["整理实验器材。"] * 57 + [
        "先复习反射系数。",
        "接下来插讲史密斯圆图。往年考推导。",
        "今年期末要会从图上读出归一化阻抗，圆图推导不要求。以后做阻抗匹配会用到它。",
        "老师，这次要推导吗？",
        "接着讲驻波比。",
    ]
    if correction:
        lines.append("更正，今年期末圆图推导也要求。")
    return [
        dict(text=text, start_ms=i * 1000, end_ms=i * 1000 + 960, speaker="student" if i == 60 else "teacher")
        for i, text in enumerate(lines)
    ]


def history(profile):
    rows = []
    for i, (role, resistance, reactance) in enumerate((("slides", 0.6, 0.8), ("supplement", 1.2, -0.5))):
        rows.append(
            dict(
                role=role,
                page=13 if not i else 155,
                age_days=85 - i * 31,
                question=f"阻抗圆图交点为等电阻圆{resistance}和电抗弧{reactance}，读出归一化阻抗？",
                options=[f"{resistance}{reactance:+}j", f"{resistance}{-reactance:+}j", "零", "无法判断"],
                reason="先找等电阻圆，再沿电抗弧看正负。",
                reflection=None,
            )
        )
    if profile == "helped":
        return [{**rows[0], "reflection": {"kind": "hint", "revision": 1}}]
    if profile == "empty":
        return []
    if profile != "independent":
        raise ValueError(profile)
    return rows


def require_lab():
    if not __debug__ or os.getenv("ALAN_PRODUCTIVITY_DEMO") != "1":
        raise RuntimeError("Only enable ALAN_PRODUCTIVITY_DEMO=1 in a dedicated local test database")
    from sqlalchemy import text

    from learning.db import engine

    root = Path(os.environ["FILE_ROOT"]).resolve()
    if (
        engine.url.host not in ("127.0.0.1", "localhost")
        or not engine.url.database.startswith("alan_productivity")
        or not (root / ".alan-test-only").is_file()
        or os.getenv("TEST_BACKEND") != "http://127.0.0.1:8010"
    ):
        raise RuntimeError("Requires loopback server, alan_productivity* DB and .alan-test-only in FILE_ROOT")
    with engine.connect() as db:
        if db.execute(text("select current_database()")).scalar() != engine.url.database:
            raise RuntimeError("Database mismatch")


def add_history(db, owner, course, files, profile):
    from learning import practice, study
    from learning.workspace_schema import activities

    result = []
    for event in history(profile):
        stamp = time.time_ns() // 1_000_000 - event["age_days"] * 86400000
        key = str(uuid4())
        product = practice.validate_quiz(
            dict(question=event["question"], options=event["options"], correct=0, explanation=event["reason"])
        )
        source = dict(course_id=course, asset_id=files[event["role"]], page=event["page"])
        db.execute(
            activities.insert().values(
                id=key, owner=owner, kind="quiz", created=stamp - 50000, product=product, source=source
            )
        )
        view = study.submit(
            db, study.owned(db, owner, key, True), study.Answer(choice=0, reason=event["reason"])
        )
        answer = dict(
            view["answer"], submitted_at=stamp, assistance="none", assistance_at=None, assessment_version=1
        )
        db.execute(
            activities.update()
            .where(activities.c.id == key)
            .values(
                answered_at=stamp,
                touched_at=stamp,
                answer=answer,
                reflection=dict(event["reflection"], at=stamp + 1) if event["reflection"] else None,
            )
        )
        result.append(key)
    return result


def index_asset(owner, key):
    from sqlalchemy import select, update

    from learning import library_index
    from learning.db import Asset, sessions
    from learning.library_schema import documents

    lease = str(uuid4())
    with sessions.begin() as db:
        asset = db.get(Asset, key)
        assert asset.owner == owner
        db.execute(update(documents).where(documents.c.asset_id == key).values(lease=lease))
    library_index.process(asset, lease, None, 1)
    with sessions() as db:
        assert db.scalar(select(documents.c.state).where(documents.c.asset_id == key)) == "ready"


def seed_student(client, name, password, profile, sources, *, audio=None, correction=False, queued=False):
    """For newly generated pytest users only; there is no public demo route."""
    from sqlalchemy import update

    from learning.classroom_schema import recordings
    from learning.db import sessions

    who = client.post("/api/login", json=dict(name=name, password=password)).raise_for_status().json()
    owner = who["id"]
    assert client.get("/api/classroom/lessons").raise_for_status().json() == []
    for days, term, course, chapter in (
        (100, "秋季", "微波技术", "史密斯圆图"),
        (0, "春季", "射频电路", "阻抗匹配"),
        (1, "春季", "细胞生物学", "显微镜校准"),
    ):
        start = datetime.now(UTC) - timedelta(days=days, hours=2)
        client.post(
            "/api/classroom/schedule",
            json=dict(
                term=term,
                course=course,
                chapter=chapter,
                starts=start.isoformat(),
                ends=(start + timedelta(hours=1)).isoformat(),
            ),
        ).raise_for_status()
    lessons = client.get("/api/classroom/lessons").raise_for_status().json()
    old, unrelated, new = lessons
    files = {}
    for role, (filename, raw) in sources.items():
        course = (new if role == "target" else unrelated if role == "other" else old)["course_id"]
        key = (
            client.post("/api/files", params=dict(name=filename, course_id=course), content=raw)
            .raise_for_status()
            .json()["id"]
        )
        files[role] = key
        index_asset(owner, key)
    client.put(
        "/api/classroom/lessons/" + old["id"],
        json=dict(
            starts=datetime.fromtimestamp(old["starts"], UTC).isoformat(),
            ends=datetime.fromtimestamp(old["ends"], UTC).isoformat(),
            material_id=files["slides"],
            chapter=old["chapter"],
        ),
    ).raise_for_status()
    key = str(uuid4())
    path = "/api/classroom/recordings/" + key
    if audio is None:
        # A silent track exercises byte storage. Only an explicit synthetic
        # speech fixture should be used for testing actual audio perception.
        output = BytesIO()
        with wave.open(output, "wb") as track:
            track.setparams((1, 2, 16000, 0, "NONE", ""))
            track.writeframes(bytes(64000 * 32))
        audio = output.getvalue()
    client.put(
        path, json=dict(lesson_id=old["id"], sha256=sha256(audio).hexdigest(), size=len(audio))
    ).raise_for_status()
    for offset in range(0, len(audio), 1024 * 1024):
        client.put(
            path + f"/chunk?offset={offset}", content=audio[offset : offset + 1024 * 1024]
        ).raise_for_status()
    with sessions.begin() as db:
        if not queued:
            db.execute(
                update(recordings)
                .where(recordings.c.id == key, recordings.c.owner == owner)
                .values(status="ready", segments=transcript(correction), evidence=[])
            )
        activities = add_history(db, owner, old["course_id"], files, profile)
    return dict(
        owner=owner,
        lesson=old["id"],
        course=old["course_id"],
        current=new["course_id"],
        other=unrelated["course_id"],
        files=files,
        recording=key,
        activities=activities,
    )


def sample_student(client, accounts, profile, request):
    """Retire only this test's unfinished OCR jobs when its assertions finish."""
    from sqlalchemy import delete, select

    from learning.db import Asset, sessions
    from learning.library_schema import scans

    sample = seed_student(client, accounts[0][0], accounts[1], profile, build_course())

    def retire_scans():
        asset_ids = select(Asset.id).where(
            Asset.owner == sample["owner"], Asset.id.in_(sample["files"].values())
        )
        with sessions.begin() as db:
            db.execute(delete(scans).where(scans.c.asset_id.in_(asset_ids)))

    request.addfinalizer(retire_scans)
    return sample


def main():
    import argparse

    import httpx

    from learning.auth import hasher
    from learning.db import User, sessions

    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--out", type=Path, required=True, help="New private directory outside the repository"
    )
    parser.add_argument("--correction", action="store_true")
    parser.add_argument(
        "--queued", action="store_true", help="Leave the independent sample for the dedicated ASR replay"
    )
    args = parser.parse_args()
    require_lab()
    out = args.out.resolve()
    if out.is_relative_to(Path(__file__).resolve().parents[3]):
        raise SystemExit("Use a private directory outside the checkout")
    out.mkdir(mode=0o700, parents=True, exist_ok=False)
    sources = build_course()
    for filename, body in sources.values():
        (out / filename).write_bytes(body)
    (out / "transcript.json").write_text(json.dumps(transcript(args.correction), ensure_ascii=False))
    manifest = {}
    password = secrets.token_urlsafe(24)
    (out / "password").write_text(password)
    for profile in ("independent", "helped", "empty"):
        name = f"demo-{profile}-{uuid4().hex[:8]}"
        with sessions.begin() as db:
            db.add(User(name=name, password_hash=hasher.hash(password)))
        with httpx.Client(
            base_url=os.environ["TEST_BACKEND"],
            trust_env=False,
            timeout=30,
            headers={"X-Learning-Client": "1"},
        ) as client:
            record = seed_student(
                client,
                name,
                password,
                profile,
                sources,
                correction=args.correction,
                queued=args.queued and profile == "independent",
            )
        manifest[profile] = dict(record, name=name)
    (out / "students.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2))
    print("Created three isolated synthetic students. Credentials remain in the private output directory.")


if __name__ == "__main__":
    main()
