"""Discover dated classroom commitments without asking the student to create a task.

A notice is evidence, never an alarm. Keep delivery, completion and the
student's own chosen reminder separate. Never rewrite the original transcript.
"""
import asyncio
import logging
import re
import time
import wave
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert

from .advice_policy import settings
from .classroom_schema import recordings, lessons, courses
from .db import Base, sessions
from .study_evidence import number

log = logging.getLogger(__name__)
digests = sa.Table("classroom_notices",Base.metadata,
    sa.Column("recording_id",sa.ForeignKey("recordings.id",ondelete="CASCADE"),primary_key=True),
    sa.Column("owner",sa.ForeignKey("users.id",ondelete="CASCADE"),nullable=False,index=True),
    sa.Column("items",sa.JSON,nullable=False),
    sa.Column("retry_at",sa.BigInteger,nullable=True,index=True),
    sa.Column("attempts",sa.Integer,nullable=False))
N = r"[\d零〇一二两三四五六七八九十]"
DAY = re.compile(rf"(?<!{N})({N}{{1,2}})月({N}{{1,3}})(?:号|日)")
EXAM = re.compile(r"考试|期末考|期中考|笔试|测验|考核")
SUBJECT = re.compile(r"作业|报告|论文|设计稿|实验册|实验结果")
SUBMIT = re.compile(r"提[交缴]|交(?:齐|上|给|作业|报告|论文)|上交|交一下|交到|截止|收作业|交$|交[，。]")
DENY = re.compile(r"往年|去年|上学期|上一届|举个例子|假[设如]|比如[说是]?|如果|比方|可能是|不确定|说错|记错|不是|取消|不用交|无需|不考|不再|暂定|[？?]")
EARLY = re.compile(r"^.{0,10}?(?:之前|以前|前交|前提[交缴]|前[，。]|前$)")
SPLIT = re.compile(r"[。？！?!；;\n]")
TIME = re.compile(r"([01]?\d|2[0-3])[:：]([0-5]\d)\s*[-至到~—～]\s*([01]?\d|2[0-3])[:：]([0-5]\d)")


def when(match, taught):
    try:
        month, day = [int(number(x)) for x in match.groups()]
        year = taught.year + (month < taught.month and taught.month-month >= 8)
        value = date(year,month,day)
        if taught <= value <= taught+timedelta(days=130):
            return value
    except ValueError:
        pass


def hits(text,taught):
    if re.search(r"[？?]",text):
        return
    for part in SPLIT.split(text.replace(" ","")):
        # Reject questions even when the previous sentence contained a date.
        if DENY.search(part):
            continue
        for match in DAY.finditer(part):
            target = when(match,taught)
            if not target:
                continue
            pre, post = part[:match.start()],part[match.end():]
            left,right = pre[-24:],post[:23]
            if DAY.search(left):
                left = left[list(DAY.finditer(left))[-1].end():]
            if DAY.search(right):
                right = right[:DAY.search(right).start()]
            near = left+right
            submit = SUBMIT.search(near) and (SUBJECT.search(near) or "提交时间" in left or "截止" in left)
            exam = EXAM.search(left[-12:]) or EXAM.search(right[:14])
            # "一月四号的考试，那么作业已经发布" isn't a homework deadline.
            if EXAM.match(right.lstrip("的这个相应")):
                submit = False
            if submit and (SUBMIT.search(right[:17]) or SUBMIT.search(left[-12:]) or EARLY.search(right)):
                kind = "homework"
            elif exam:
                kind = "exam"
            else:
                continue
            before = bool(EARLY.search(right)) and kind=="homework"
            # Trim to a literal span of speech, keeping the date in the middle.
            if before or kind=="homework":
                bounds=[i for i in (left.rfind("作业"),left.rfind("所以"),left.rfind("一定要")) if i>=0]
                if bounds:
                    left=left[max(bounds):]
            if kind=="exam":
                if "一个部分" in left:
                    left=left[left.rfind("一个部分"):]
                right=right.split("，")[0]
            quote=(left+match.group()+right).strip(" ，、")
            yield {"kind":kind,"day":target.isoformat(),"early":before,"quote":quote,
                   "clock":TIME.search(post[:17]).group() if TIME.search(post[:17]) else None}


def evidence(seg,index,*,ms=None,reheard=False):
    start = ms if ms is not None else int(seg["start_ms"])
    return dict(segment=index,start_ms=start,play_ms=max(0,start-(3200 if reheard else 1300)),
                end_ms=start+7800 if reheard else int(seg.get("end_ms") or (start+11000))+900,
                reheard=reheard)


def recover(path,start,end):
    from . import speech
    with wave.open(str(path),"rb") as stream:
        if stream.getframerate()!=16000 or stream.getsampwidth()!=2 or stream.getnchannels()!=1:
            return []
        stream.setpos(start*16)
        pcm=stream.readframes((end-start)*16)
    return asyncio.run(speech.recognize(pcm,include_words=True))


def gaps(segments):
    # Repair only a short gap at a specific hand-off. This is not a full re-transcription.
    for i,(first,last) in enumerate(zip(segments,segments[1:])):
        tail=first["text"][-38:]
        if not (re.search("作业|提交|截止|上交|论文|报告",tail) and
                re.search("交|截止|之前|作业|报告",last["text"]) and DAY.search(last["text"])):
            continue
        stop=first.get("end_ms",0)
        if stop and 1600<=last["start_ms"]-stop<=20000:
            start=max(0,(int(stop)-7600)//100*100)
            end=min(start+34000,(int(last.get("end_ms") or last["start_ms"]+6000)+199)//100*100)
            yield i,start,end


def repaired(raw,start,taught):
    for seg in raw:
        words=[w for w in (seg.get("words") or []) if w.get("text") and isinstance(w.get("start_time"),int)]
        if not words:
            continue
        joined="".join(w["text"] for w in words)
        for match in DAY.finditer(joined):
            # Use only the same utterance and exact word spans returned by ASR.
            target=when(match,taught)
            if not target:
                continue
            left=joined[:match.start()][-25:]
            right=joined[match.end():][:16]
            if following:=DAY.search(right):
                right=right[:following.start()]
            if not (re.search(r"(?:作业|报告|论文).{0,12}(?:提交|上交|交|截止).{0,8}$",left)
                    or EARLY.search(right)):
                continue
            if DENY.search(left+right[:6]):
                continue
            n=0
            for word in words:
                n+=len(word["text"])
                if n>match.start():
                    cue=start+word["start_time"]
                    break
            else:
                continue
            before=bool(EARLY.search(right))
            prefix=left[-8:] if before else left[max(0,left.rfind("作业")):]
            suffix=right.split("之前")[0]+"之前" if "之前" in right else right[:6] if before else ""
            yield dict(day=target.isoformat(),kind="homework",early=before,
                       quote=prefix+match.group()+suffix,clock=None),cue


def collect(segments,taught,path=None):
    groups={}
    def append(hit,anchor):
        kind,day=hit["kind"],hit["day"]
        group=groups.setdefault((kind,day),{"kind":kind,"day":day,"anchors":[]})
        if hit.get("clock"):
            group["clock"]=hit["clock"]
        anchor.update(quote=hit["quote"],early=hit["early"])
        anchors=group["anchors"]
        same=next((a for a in anchors if a["early"]==anchor["early"]),None)
        if not same:
            anchors.append(anchor)
        elif anchor["reheard"]:
            anchors[anchors.index(same)]=anchor
    for i,s in enumerate(segments):
        for hit in hits(s["text"],taught):
            append(hit,evidence(s,i))
    failed=False
    if path is not None and path.is_file():
        for index,start,end in list(gaps(segments))[:2]:
            try:
                heard = recover(path,start,end)
                for hit,cue in repaired(heard,start,taught):
                    group=groups.get(("homework",hit["day"]))
                    if not start<=cue<end or not group:
                        continue
                    if hit["early"] and not any(a["early"] and abs(a["start_ms"]-cue)<=8000 for a in group["anchors"]):
                        # The words may omit the object. Match the same date and
                        # "before" in the original assignment, never assign a new one.
                        continue
                    match=index+int(cue>=segments[index+1]["start_ms"])
                    append(hit,evidence(segments[match],match,ms=cue,reheard=True))
            except Exception as exc:
                log.info("Date fragment unavailable (%s)",type(exc).__name__)
                failed=True
    for (kind,day),group in groups.items():
        group["anchors"].sort(key=lambda a:a["start_ms"])
        if kind=="exam" and not group.get("clock"):
            for i,s in enumerate(segments):
                if abs(group["anchors"][0]["start_ms"]-s["start_ms"])>30000:
                    continue
                when_exam=TIME.search(s["text"])
                if when_exam and any(str(when(m,taught))==day for m in DAY.finditer(s["text"])) and (
                        not SUBJECT.search(s["text"]) and re.search(r"证件|考场|考试|考证",s["text"])):
                    group["clock"]=when_exam.group()
                    if group["anchors"][0]["segment"]!=i:
                        group["anchors"].insert(0,dict(evidence(s,i),quote=s["text"][:90],early=False))
                    break
    return list(groups.values()),failed


def enqueue(db, owner, rid):
    # New transcripts are queued by the classroom worker. Older ones require
    # an explicit, owner-scoped replay, never a global scan on app startup.
    db.execute(insert(digests).values(recording_id=rid,owner=owner,items=[],retry_at=0,
                                      attempts=0).on_conflict_do_nothing())


def replay(db, owner, since):
    r,l=recordings.c,lessons.c
    ids=db.scalars(sa.select(r.id).join_from(recordings,lessons).where(
        r.owner==owner,l.owner==owner,~l.cancelled,l.starts>=since,
        r.status.in_(["ready","transcribed"]),r.segments.is_not(None)))
    for rid in ids:
        enqueue(db,owner,rid)


def work_once(root,owner=None):
    from .lesson_marks import teaching_held
    r,l,d = recordings.c,lessons.c,digests.c
    with sessions.begin() as db:
        query=sa.select(digests,r.segments,l.starts).select_from(digests.join(
            recordings,d.recording_id==r.id).join(lessons,r.lesson_id==l.id)).where(
            r.owner==d.owner,l.owner==d.owner,~l.cancelled,~teaching_held(r.owner,l.course_id),
            d.retry_at<=int(time.time()),r.segments.is_not(None))
        if owner:
            query=query.where(d.owner==owner)
        row=db.execute(query.order_by(d.retry_at,l.starts.desc()).limit(1).with_for_update(
            skip_locked=True,of=digests)).mappings().first()
        if not row:
            return False
        stamp=int(time.time())
        try:
            zone=ZoneInfo(settings(db,row.owner).timezone)
            taught=datetime.fromtimestamp(row.starts,zone).date()
            items,failed=collect(row.segments or [],taught,root/"recordings"/row.recording_id)
        except Exception as exc:
            items,failed=row["items"],True
            log.warning("Classroom notice check unavailable (%s)",type(exc).__name__)
        db.execute(digests.update().where(d.recording_id==row.recording_id).values(
            attempts=row.attempts+1,retry_at=(stamp+300*(row.attempts+1) if failed and row.attempts<2 else None),
            items=items))
    return True


def notices(db,owner,today):
    from .continuations import item
    d,r,l,c=digests.c,recordings.c,lessons.c,courses.c
    rows=db.execute(sa.select(d.recording_id,d["items"],c.name,l.starts,l.course_id).select_from(
        digests.join(recordings,d.recording_id==r.id).join(lessons,r.lesson_id==l.id)
        .join(courses,l.course_id==c.id)).where(
            d.owner==owner,r.owner==owner,l.owner==owner,c.owner==owner,~l.cancelled)
            .order_by(l.starts.desc()))
    seen=set()
    for row in rows:
        for fact in row[1] or []:
            day=date.fromisoformat(fact["day"])
            kind=fact["kind"]
            identity=[row.course_id,kind,day.isoformat()]
            if tuple(identity) in seen:
                continue
            seen.add(tuple(identity))
            delta=(day-today).days
            early=any(a.get("early") for a in fact["anchors"])
            date_text=f"{day.month} 月 {day.day} 日"
            time_text=fact.get("clock","").replace("~","–")
            name="考试" if kind=="exam" else "交作业"
            if kind=="exam":
                reason=date_text+" "+time_text if time_text else date_text+"考试"
            else:
                reason=date_text+("前提交" if early else "提交")
                reason+=("，"+time_text) if time_text else "，这段没有说具体几点。"
            sources=[dict(a,recording_id=row.recording_id,course_id=row.course_id,
                course=row.name,lesson_starts=row.starts,preview=True) for a in fact["anchors"]]
            yield item("notice",identity,name,reason,course=row.name,course_id=row.course_id,action=kind,
                       day=day.isoformat(),days=delta,early=early,anchors=sources,
                       archive=("passed" if delta<0 and kind=="exam" else
                                "unconfirmed" if delta<=-3 and kind=="homework" else ""))
