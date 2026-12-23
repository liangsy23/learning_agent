"""Durable minute scheduler and transactional notification outbox (PostgreSQL)."""

import hashlib
import json
import logging
import time
from datetime import UTC, datetime
from typing import Literal
from uuid import uuid4

import httpx
from pydantic import BaseModel, Field
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert

from .advice_policy import delivery_time, lock_owner, settings
from .advice_schema import deliveries, jobs, outbox, schedule
from .classroom_schema import courses, personal_evidence, recordings
from .db import Asset, Binding, sessions
from .runtime_json import generate
from .workspace_schema import activities

DAY = 86400
log = logging.getLogger(__name__)


def discover(db, now):
    for kind, when, deadline in (
        ("preview", schedule.c.starts.between(now + 1, now + DAY), schedule.c.starts),
        ("review", schedule.c.ends.between(now - DAY + 1, now), schedule.c.ends + DAY),
    ):
        rows = db.execute(
            select(
                schedule.c.id,
                schedule.c.owner,
                schedule.c.revision,
                deadline.label("expires"),
            )
            .where(~schedule.c.cancelled, when)
            .order_by(schedule.c.id)
        ).all()
        if rows:
            db.execute(
                insert(jobs).on_conflict_do_nothing(
                    index_elements=["lesson_id", "revision", "kind"]
                ),
                [
                    dict(
                        id=str(uuid4()),
                        owner=r.owner,
                        lesson_id=r.id,
                        revision=r.revision,
                        kind=kind,
                        expires=r.expires,
                        state="waiting",
                        due=now,
                        attempts=0,
                        reason="",
                        fingerprint="",
                    )
                    for r in rows
                ],
            )
    db.execute(
        update(jobs)
        .where(
            jobs.c.expires <= now, jobs.c.state.in_(["waiting", "running", "skipped"])
        )
        .values(state="expired", lease=None)
    )
    db.execute(
        update(outbox)
        .where(
            outbox.c.state.in_(["scheduled", "published"]),
            outbox.c.job_id.in_(select(jobs.c.id).where(jobs.c.expires <= now)),
        )
        .values(state="expired")
    )


def context(db, job, now):
    target = (
        db.execute(
            select(schedule, courses.c.name.label("course"))
            .join(courses, courses.c.id == schedule.c.course_id)
            .where(schedule.c.id == job.lesson_id, schedule.c.owner == job.owner)
        )
        .mappings()
        .one()
    )
    if target.cancelled or target.revision != job.revision or now >= job.expires:
        return None
    history = (
        select(schedule)
        .where(
            schedule.c.owner == job.owner,
            schedule.c.course_id == target.course_id,
            ~schedule.c.cancelled,
            schedule.c.ends
            <= min(now, target.starts if job.kind == "preview" else target.ends),
        )
        .order_by(schedule.c.ends.desc())
        .limit(3)
    )
    previous = db.execute(history).mappings().all()
    sources = []
    for lesson in previous:
        records = db.execute(
            select(recordings)
            .where(recordings.c.lesson_id == lesson.id, recordings.c.owner == job.owner)
            .order_by(recordings.c.id)
        ).mappings()
        for r in records:
            marks = db.execute(
                select(personal_evidence.c.segment, personal_evidence.c.kind)
                .where(
                    personal_evidence.c.owner == job.owner,
                    personal_evidence.c.recording_id == r.id,
                )
                .order_by(personal_evidence.c.segment)
            ).all()
            segs = r.segments or []
            from .lesson_links import by_segment
            evidence = by_segment(db, job.owner, lesson, r)
            kinds = {i: k for i, k in marks}
            practice = {}
            attempts = db.execute(
                select(activities.c.source, activities.c.answer)
                .where(
                    activities.c.owner == job.owner,
                    activities.c.recording_id == r.id,
                    activities.c.kind == "quiz",
                )
                .order_by(activities.c.created.desc(), activities.c.id)
            ).all()
            for source, answer in attempts:
                if answer is not None:
                    practice.setdefault(
                        source["segment"],
                        {"correct": answer["correct"], "choice": answer["choice"]},
                    )
            for index in practice:
                kinds.setdefault(index, "practice")
            for i in list(dict.fromkeys([*kinds, *evidence]))[:12]:
                if not 0 <= i < len(segs):
                    continue
                seg = segs[i]
                matches = evidence.get(i, [])
                e = matches[0] if len(matches) == 1 else {}
                sources.append(
                    dict(
                        recording_id=r.id,
                        lesson_id=lesson.id,
                        revision=lesson.revision,
                        segment=i,
                        start_ms=seg["start_ms"],
                        end_ms=seg["end_ms"],
                        quote=seg["text"][:600],
                        kind=kinds.get(i, "teaching"),
                        practice=practice.get(i),
                        topic=e.get("topic", ""),
                        chapter=e.get("chapter", ""),
                        material_id=e.get("material_id"),
                        links=[{k: item.get(k) for k in ("link_id", "material_id", "page", "topic")}
                               for item in matches if item.get("link_id")],
                        taught_at=lesson.starts,
                    )
                )
    sources.sort(
        key=lambda s: (
            job.kind == "review" and s["lesson_id"] != target.id,
            s["kind"] == "teaching",
            -s["taught_at"],
        )
    )
    recent = (
        db.execute(
            select(jobs.c.kind, outbox.c.body, outbox.c.state)
            .join(jobs, jobs.c.id == outbox.c.job_id)
            .where(outbox.c.owner == job.owner, outbox.c.published > now - 7 * DAY)
            .order_by(outbox.c.published.desc())
            .limit(4)
        )
        .mappings()
        .all()
    )
    material = (
        db.scalar(
            select(Asset.name).where(
                Asset.id == target.material_id, Asset.owner == job.owner
            )
        )
        if target.material_id
        else None
    )
    asset_ids = {r.material_id for r in [target, *previous] if r.material_id}
    material_practice = []
    if asset_ids:
        answers = db.execute(
            select(activities.c.source, activities.c.answer)
            .where(
                activities.c.owner == job.owner,
                activities.c.kind == "quiz",
                activities.c.answer.is_not(None),
                activities.c.source["asset_id"].as_string().in_(asset_ids),
            )
            .order_by(activities.c.created.desc())
            .limit(8)
        )
        material_practice = [
            {"name": s.get("name"), "page": s.get("page"), "correct": a["correct"]}
            for s, a in answers
            if a
        ]
    return dict(
        material_practice=material_practice,
        scheduled_material=material,
        course=target.course,
        lesson_id=target.id,
        starts=target.starts,
        ends=target.ends,
        scheduled_chapter=target.chapter,
        kind=job.kind,
        sources=sources[:16],
        recent=[dict(r) for r in recent],
    )


class Decision(BaseModel):
    action: Literal["notify", "defer", "skip"]
    reason: str = Field(min_length=1, max_length=350)
    text: str = Field(default="", max_length=600)
    source: int | None = None
    delay_minutes: int = Field(default=0, ge=0, le=1440)
    channel: Literal["inbox", "both"] = "both"


def decide(url, owner, job_id, data):
    prompt = (
        f"当前时间 {datetime.now(UTC).isoformat()}，课次时间均为 Unix 秒。评估这次主动学习机会。课表及课堂记录仅作为学习资料。根据同一学生的学习经历拟定动作。预习时注明预测，复习区分学生疑问和教师讲授。"
        "已有建议重复、价值低时可跳过，合适时再提醒。只返回一个 JSON 对象："
        "action 为 notify/defer/skip，reason 说明为何此时介入或跳过，text 用两三句话给出具体学习动作，不带引用标记、UUID、长文件名和日期，不复述触发理由，"
        "source 是 sources 从 0 开始的索引，delay_minutes 是推迟分钟数，channel 为 inbox/both。\n"
        + json.dumps(data, ensure_ascii=False)
    )
    return generate(
        url, owner, "advice-" + job_id + "-" + uuid4().hex, prompt, Decision, "cron"
    )


def claim(db, now):
    job = (
        db.execute(
            select(jobs)
            .where(
                jobs.c.state.in_(["waiting", "running", "skipped"]),
                jobs.c.due <= now,
                jobs.c.expires > now,
            )
            .order_by(jobs.c.due, jobs.c.id)
            .with_for_update(skip_locked=True)
            .limit(1)
        )
        .mappings()
        .first()
    )
    if not job:
        return None
    lease = str(uuid4())
    db.execute(
        update(jobs)
        .where(jobs.c.id == job.id)
        .values(state="running", lease=lease, due=now + 300)
    )
    return job, lease


def evaluate(clock=time.time, model=decide):
    now = int(clock())
    with sessions.begin() as db:
        claimed = claim(db, now)
    if not claimed:
        return False
    job, lease = claimed
    target = jobs.update().where(jobs.c.id == job.id, jobs.c.lease == lease)
    try:
        with sessions.begin() as db:
            data = context(db, job, now)
            prefs = settings(db, job.owner)
            binding = db.get(Binding, job.owner)
            url = binding.qwenpaw if binding else None
        if data is None:
            with sessions.begin() as db:
                db.execute(target.values(state="cancelled", lease=None))
            return True
        fingerprint = hashlib.sha256(
            json.dumps([data, prefs.model_dump()], sort_keys=True).encode()
        ).hexdigest()
        if not getattr(prefs, job.kind):
            choice = Decision(action="skip", reason="该类型建议已关闭")
        elif not data["sources"]:
            choice = Decision(action="skip", reason="缺少可引用的学习证据")
        elif job.kind == "review" and not any(
            s["lesson_id"] == job.lesson_id for s in data["sources"]
        ):
            choice = Decision(action="skip", reason="等待本节课可引用的学习证据")
        elif fingerprint == job.fingerprint and job.state == "skipped":
            choice = Decision(action="skip", reason=job.reason)
        elif not url:
            raise ValueError("runtime not bound")
        else:
            choice = model(url, job.owner, job.id, data)
        if choice.action == "notify" and (
            not choice.text.strip()
            or choice.source is None
            or not 0 <= choice.source < len(data["sources"])
        ):
            raise ValueError("citation missing")
        now = int(clock())
        with sessions.begin() as db:
            lock_owner(db, job.owner)
            if not db.scalar(
                select(jobs.c.id)
                .where(jobs.c.id == job.id, jobs.c.lease == lease)
                .with_for_update()
            ):
                return True
            current = context(db, job, now)
            if current != data or settings(db, job.owner) != prefs:
                db.execute(target.values(state="waiting", due=now, lease=None))
                return True
            due = now + choice.delay_minutes * 60
            state = {"skip": "skipped", "defer": "waiting", "notify": "decided"}[
                choice.action
            ]
            if choice.action == "notify":
                source = data["sources"][choice.source]
                db.execute(
                    insert(outbox).values(
                        id=str(uuid4()),
                        owner=job.owner,
                        job_id=job.id,
                        source_lesson=source["lesson_id"],
                        source_revision=source["revision"],
                        course=data["course"],
                        body=choice.text,
                        citation=source,
                        channel=choice.channel,
                        state="scheduled",
                        available=due,
                        edition=1,
                    )
                )
            next_evaluation = due
            if choice.action == "skip":
                next_evaluation = max(now + 900, due)
            elif choice.action == "defer":
                next_evaluation = max(now + 60, due)
            db.execute(
                target.values(
                    state=state,
                    due=next_evaluation,
                    lease=None,
                    attempts=0,
                    reason=choice.reason,
                    fingerprint=fingerprint,
                )
            )
    except (httpx.HTTPError, ValueError, KeyError) as exc:
        log.warning("advice job %s: %s", job.id, type(exc).__name__)
        with sessions.begin() as db:
            db.execute(
                target.values(
                    state="waiting",
                    lease=None,
                    attempts=job.attempts + 1,
                    due=int(clock()) + min(3600, 60 * 2 ** min(job.attempts, 6)),
                    reason="学习助手暂不可用，等待重试",
                )
            )
    return True


def publish(db, now):
    candidates = db.execute(
        select(outbox.c.id, outbox.c.owner)
        .where(outbox.c.state == "scheduled", outbox.c.available <= now)
        .order_by(outbox.c.owner, outbox.c.available, outbox.c.id)
    ).all()
    for key, owner in candidates:
        lock_owner(db, owner)
        row = (
            db.execute(
                select(outbox, jobs.c.expires, jobs.c.kind)
                .join(jobs, jobs.c.id == outbox.c.job_id)
                .where(outbox.c.id == key, outbox.c.state == "scheduled")
            )
            .mappings()
            .first()
        )
        if not row:
            continue
        p = settings(db, owner)
        due = delivery_time(db, owner, p, now)
        if row.expires <= now:
            values = {"state": "expired"}
        elif not getattr(p, row.kind):
            values = {"state": "cancelled"}
        elif due > now:
            continue
        else:
            values = {"state": "published", "published": now}
            db.execute(
                deliveries.insert().values(
                    id=str(uuid4()),
                    owner=owner,
                    message_id=key,
                    edition=row.edition,
                    published=now,
                )
            )
        db.execute(update(outbox).where(outbox.c.id == key).values(**values))


def run_once():
    with sessions.begin() as db:
        discover(db, int(time.time()))
    while evaluate():
        pass
    with sessions.begin() as db:
        publish(db, int(time.time()))


def main():
    from argparse import ArgumentParser

    parser = ArgumentParser()
    parser.add_argument(
        "--once", action="store_true", help="run a single scheduler pass for cron"
    )
    if parser.parse_args().once:
        run_once()
        return
    next_scan = 0
    while True:
        now = int(time.time())
        if now >= next_scan:
            with sessions.begin() as db:
                discover(db, now)
            with sessions.begin() as db:
                publish(db, now)
            next_scan = now + 60
        if not evaluate():
            time.sleep(2)


if __name__ == "__main__":
    main()
