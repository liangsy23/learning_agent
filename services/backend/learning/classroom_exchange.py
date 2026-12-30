"""A classroom question uses the student's exact mark, with a short, replayable citation."""
import re

from pydantic import BaseModel, Field
from sqlalchemy import select

from .agent_schema import messages
from .classroom_schema import courses, lessons, recordings
from .study_evidence import generate, compact
from .learning_intent import explicit_capability, explicit_skill


def intent(db, cid, body):
    if (body.capability != "chat" or body.engine != "qwenpaw" or body.attachment_ids or
            body.method_state or body.knowledge_ids or body.note_id or body.method or body.line_state
            or body.workspace_ref or body.config.get("study") or body.config.get("speaking_practice")
            or re.search(r"不看这段|别看这段|(?:不要|不用|别).{0,3}(?:录音|转写)|帮我(?:写|记|存|整理|做|改)|打开|存为|记到|整堂|整节|整门|出.{0,3}题",body.text)):
        return
    # A recording is also valid study material. Keep explicit actions (e.g.
    # generating a quiz) on the same route they use for any other selection.
    if body.config.get("auto_route") is True and (explicit_capability(body.text) or explicit_skill(body.text)):
        return
    if body.source and body.source.recording_id:
        if body.source.asset_id and not re.search(r"老师|刚才|这段|原话|录音|判分|分吗|听",body.text):
            return
        return {"recording_id":str(body.source.recording_id),"segment":body.source.segment}
    if (body.source and body.source.asset_id) or (not body.quoted_message_id and not re.search(
            r"老师|这段|刚才|刚刚|判分|扣分?|误差|这句|那句|他[是说]|原话|也算|给分|偏差|肯定|百分之|[％%]",body.text)):
        return
    stmt = select(messages).where(messages.c.conversation_id==str(cid),messages.c.role=="assistant")
    if body.quoted_message_id:
        stmt = stmt.where(messages.c.id==str(body.quoted_message_id))
    row = db.execute(stmt.order_by(messages.c.ordinal.desc()).limit(1)).mappings().first()
    clip = (row and row.data.get("classroom_clip")) or {}
    if clip and not (body.source and body.source.course_id and str(body.source.course_id)!=clip.get("course_id")):
        return {"recording_id":clip["recording_id"],"segment":clip["segment"],"previous":row.text[:500]}


def load(db, owner, spec):
    row = db.execute(select(recordings.c.id, recordings.c.segments, courses.c.name, lessons.c.starts,
                            lessons.c.course_id).select_from(recordings.join(lessons).join(courses)).where(
        recordings.c.id==spec["recording_id"],recordings.c.owner==owner,
        lessons.c.owner==owner,courses.c.owner==owner)).first()
    if not row or not 0 <= spec["segment"] < len(row.segments or []):
        return None
    return row


class Answer(BaseModel):
    segment: int
    quote: str = Field(max_length=300)
    answer: str = Field(min_length=1,max_length=1700)


def window(row,index):
    at = row.segments[index]["start_ms"]
    return {i:seg["text"][:1000] for i,seg in enumerate(row.segments)
            if abs(i-index)<=6 and abs(seg["start_ms"]-at)<=45000}


def solve(db,run,origin):
    req=run["payload"]["classroom_question"]
    data=load(db,run["owner"],req)
    if data is None:
        return None
    return generate(origin,run["owner"],
        "你要帮助学生核对一段课堂转写。只基于原话回答，上一轮答复和学生的猜测都不是证据。"
        "选最直接支撑答案的一段，segment 为所给编号，quote 逐字摘 8 至 70 字，answer 直接回答，不重复原话或编号。"
        "区别读数近似、解题错误和评分标准。未明确的数值、百分比、截止时分、扣分规则都不能推测或保证。"
        "若不能核实就说明这段没交代，并把引用指向最接近的内容。遇到语音转写疑似错字请提示回听。", {
            "课程":data.name,"问题":run["text"],"学生标记":req["segment"],
            "上轮答复":req.get("previous",""),"附近转写":window(data,req["segment"])},Answer,
            thinking=run["payload"].get("reasoning_effort"))


def publish(db,row,answer):
    req=row.payload["classroom_question"]
    data=load(db,row.owner,req)
    if not data:
        return "暂时找不到原来标记的课堂转写。请从课堂记录里重新选一段。",{}
    nearby=window(data,req["segment"])
    supported = (answer and answer.segment in nearby and len(compact(answer.quote))>=4
                 and compact(answer.quote) in compact(nearby[answer.segment]))
    index = answer.segment if supported else req["segment"]
    seg = data.segments[index]
    reply = answer.answer if supported else "没能在这段转写中核实。可以先听听标记附近的原话。"
    # Do not turn a speculative tolerance into a guarantee, even on follow-up.
    if supported and re.search(r"误差|扣分?|判分|给分|容差|偏差",row.text+reply) and re.search(
            r"\d+(?:\.\d+)?\s*[％%]|百分之",row.text+reply) and not re.search(
            r"\d+(?:\.\d+)?\s*[％%]|百分之",seg["text"]):
        reply = "不能保证。这段原话没有给出具体的百分比，也不能据此判断某一次作答一定不扣分。"
    start = max(0,(int(seg["start_ms"])-1200)//1000*1000)
    end = (int(seg.get("end_ms") or start+9000)+9999)//1000*1000
    if index != req["segment"]:
        start = max(start,int(seg["start_ms"])-2000)
    end = min(end, max(start+1000, int(data.segments[-1].get("end_ms") or end)))
    return reply, {"classroom_clip":{
        "course_id":data.course_id,"course":data.name,"recording_id":data.id,"lesson_starts":data.starts,
        "segment":index,"start_ms":start,"end_ms":end,"preview":True}}
