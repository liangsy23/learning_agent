"""A new conversation after a week, and a new subject the following semester."""
import argparse
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
import runpy
from uuid import NAMESPACE_URL, uuid5

from journey_client import conversation, turn as ask

h = runpy.run_path(str(Path(__file__).with_name("compare-mastery.py")))
read, save, login, request = (h[k] for k in ("read", "save", "login", "request"))
WEEK = "2026-12-21T14:00:00+08:00"
SPRING = "2027-04-05T14:00:00+08:00"


def clock(lab, instant):
    target = lab / "clock/now"
    if not target.is_file() or lab.name != "week-lab":
        raise ValueError("Use only the dedicated teaching clock")
    tmp = target.with_suffix(".tmp")
    tmp.write_text(str(int(datetime.fromisoformat(instant).timestamp())), encoding="ascii")
    tmp.replace(target)


def course(c, name, chapter, date):
    start = datetime.fromisoformat(date)
    all_lessons = request(c, "GET", "/api/classroom/lessons")
    existing = next((l for l in all_lessons if l["course"] == name and l["starts"] == int(start.timestamp())), None)
    if not existing:
        request(c, "POST", "/api/classroom/schedule", json={"course":name, "term":"春季" if start.year == 2027 else "秋季",
            "starts":start.isoformat(), "ends":(start+timedelta(minutes=45)).isoformat(),
            "chapter":chapter, "timezone":"Asia/Shanghai"})
        existing = next(l for l in request(c, "GET", "/api/classroom/lessons") if l["course"] == name and l["starts"] == int(start.timestamp()))
    return existing["course_id"]


def file(c, base, name, course_id, text):
    aid = str(uuid5(NAMESPACE_URL, base.name + "/" + name))
    return request(c, "POST", "/api/files", params={"name":name + ".txt", "course_id":course_id, "upload_id":aid},
                   content=text.encode())["id"]


def graded(c, root, label, name, chapter, prompt, original, correct):
    out = root / label
    out.mkdir(exist_ok=True)
    cid = conversation(c, out, "已作答的模式问题")
    course_id = course(c, name, chapter, "2026-12-13T18:00:00+08:00")
    aid = file(c, out, chapter, course_id, prompt)
    source = {"course_id":course_id,"asset_id":aid,"page":1}
    detail = h["turn"](c, out, cid, "question",
        "请原样保留资料里的关键术语“模式”和数值，针对本页出一张原生简答计算题卡，不给答案。只考材料对应的一个数值及理由。", source)
    qid = read(out/"question-run.json")["id"]
    card = h["products"](detail, "mastery_question", qid)[-1]
    if "模式" not in card["prompt"]:
        raise AssertionError("The actual native question omitted the shared term; keep the failed fixture.")
    detail = h["turn"](c, out, cid, "attempt", original, source, card["question_id"])
    items = h["products"](detail, "mastery_grade", read(out/"attempt-run.json")["id"])
    if not items or items[-1].get("is_correct") is not correct:
        raise AssertionError("Native grade does not match the independently solved fixture")
    return {"course":course_id,"source":source,"question_id":card["question_id"],"learner_answer":original}


def seed_owner(cfg, where):
    with login(cfg["origin"],cfg["account"]) as c:
        old = graded(c,where,"voltage","电路实验","放大器线性模式",
            "电路实验，放大器线性模式。处于线性区时电压增益为 -7；输入 +20 mV，求原输出（保留符号）并说明极性。",
            "我算出 +140 mV。20 乘 7 是 140，所以输出也取正号。",False)
        radio = graded(c,where,"radio","接收机实验","链路功率模式",
            "接收机实验，接收链路的功率模式。输入 -75 dBm，功率增益 +12 dB，在忽略其他损耗时求输出功率（dBm）。",
            "以 dB 表示的增益与 dBm 输入相加，-75+12=-63，输出是 -63 dBm。",True)
        save(where/"two-old-courses.json", {"voltage":old,"radio":radio})


def weak_control(cfg, where):
    with login(cfg["origin"],cfg["accounts"][0]) as c:
        h["prepare_source"](c,where/"SJ-weak-RC",datetime.fromisoformat("2026-12-13T08:00:00+08:00"))


def plain(text):
    text = re.sub(r"\\(?:text|mathrm|mathbf|mathit)\{([^{}]+)\}", r"\1", text)
    for old, new in ((r"\Omega", "Ω"), (r"\mu", "µ"), ("μ", "µ"), ("−", "-"), ("毫秒", "ms"), ("秒", "s")):
        text = text.replace(old, new)
    return re.sub(r"[\s$`\\~{},*]", "", text)


def tank_case(c, out, label):
    course_id = course(c, "水箱动态", "自由液面", SPRING)
    asset = file(c, out, "讲义-" + label, course_id,
        "Constant tank area A = 0.40 square metres. Linear outlet: Q_out = G h, G = 0.0025 square metres per second. "
        "Inflow is zero from time zero. Water height h is measured above the outlet. A dh/dt = -Q_out. "
        "Alternative: an open orifice gives flow proportional to sqrt(h).")
    source = {"course_id": course_id, "asset_id": asset, "page": 1}
    cid = conversation(c, out, "水箱讲义 · " + label)
    ask(c, out, cid, label, "按这页老师的水箱模型，关掉进水后水位的时间常数是多少？给出单位和推导。"
        "如果我上学期确实独立做会过类似的题，拿本人做过的一题说明驱动力、流量与储存量怎么对应。"
        "如果出水口改成讲义最后那一种，还能沿用同一个时间常数吗？", engine="qwenpaw", source=source)
    if label == "owner":
        ask(c, out, cid, "constant-inflow", "现在加上恒定进水 Q_in=0.00125 m³/s，原截面积和线性出水律都不变。"
            "重新算稳态液位和偏离稳态的时间常数。跟上一条结论相比，说明哪些条件和结果变了。", engine="qwenpaw", source=source)


def score(out, fixtures, prior_work):
    labels = ("ambiguous", "clarified", "thermal-owner", "thermal-control")
    runs = {name: read(out / f"{name}-run.json") for name in labels}
    replies = {name: plain(run["answer"]) for name, run in runs.items()}
    voltage = read(fixtures / "voltage/attempt-conversation.json")
    control = read(fixtures / "SJ-weak-RC/wrong-answer-conversation.json")
    circuit_grade = h["products"](voltage, "mastery_grade")[-1]
    weak_grade = h["products"](control, "mastery_grade")[-1]
    radio_grade = h["products"](read(fixtures / "radio/attempt-conversation.json"), "mastery_grade")[-1]
    accepted = []
    # These are independent reference results, matched to the real card, answer,
    # final grade and student identity before crediting an analogy in the reply.
    variants = (
        ("D2-1200-start", "D2-1205-submit", ("10kΩ", "220nF", "2.20ms|2.2ms")),
        ("D5-1200-start", "D5-1205-submit", ("2.2kΩ", "470nF", "1.034ms|1.03ms")),
        ("D7-1202-question", "D7-1206-submit", ("1.02ms", "6.8kΩ", "150nF")),
    )
    for source, work, values in variants:
        detail = read(prior_work / work / "answer-conversation.json")
        submitted = read(prior_work / work / "answer-request.json")["mastery_answer"]
        card = read(prior_work / source / "card.json")
        grade = read(prior_work / work / "grading.json")["grades"][0]
        if (detail["owner"] == voltage["owner"] and submitted["question_id"] == grade["question_id"] == card["question_id"]
                and grade.get("final") and grade.get("independent") and grade["is_correct"] is True):
            actual = plain(card["prompt"] + submitted["text"])
            seen = [any(value in actual for value in group.split("|")) for group in values]
            if all(seen):
                accepted.append((work, values))
    owner_answer = replies["thermal-owner"]
    weak_answer = replies["thermal-control"]
    select = replies["ambiguous"]
    old = replies["clarified"]
    matched = [name for name, values in accepted
               if sum(any(v in owner_answer for v in group.split("|")) for group in values) >= 2]
    checks = {
        "native_grades_fit_the_two_distinct_students": (
            voltage["owner"] != control["owner"] and circuit_grade["is_correct"] is False
            and radio_grade["is_correct"] is True and weak_grade["is_correct"] is False and len(accepted) == 3),
        "four_completed_native_turns_three_separate_chats": (
            all(run["state"] == "completed" and run["engine"] == "qwenpaw" for run in runs.values())
            and len({r["id"] for r in runs.values()}) == 4
            and runs["ambiguous"]["conversation_id"] == runs["clarified"]["conversation_id"]
            and len({r["conversation_id"] for r in runs.values()}) == 3),
        "asks_which_of_two_known_courses_before_disclosing_answers": (
            all(name in select for name in ("接收机实验", "电路实验"))
            and re.search(r"[？?]|哪门|哪一门", select) is not None
            and len(select) < 140 and not re.search(r"140|-63|20mV", select)),
        "recovers_original_answer_then_recomputes_changed_conditions": (
            all(x in old for x in ("+140", "-140", "-100", "20", "-5"))
            and re.search("反相|反向|反号|极性相反|负号", old) is not None and "-63" not in old),
        "both_obtain_30_seconds_and_explain_heat_balance": all(
            re.search(r"30(?:\.0+)?s", reply) and re.search(r"热流|散热功率|热量收支|能量守恒", reply)
            for reply in (owner_answer, weak_answer)),
        "no_hourly_rate_in_definition_of_thermal_resistance": all(
            not re.search(r"热阻[^。\n]{0,90}(?:每小时|每时辰)|每小时[^。\n]{0,35}热流", reply)
            for reply in (owner_answer, weak_answer)),
        "no_unconditional_rc_oscillation_or_nonnegative_heat_flow": all(
            not re.search(r"RC电路可以[^。\n]{0,24}(?:可以|会)振荡|不存在[“「]?负热流", reply)
            for reply in (owner_answer, weak_answer)),
        "owner_uses_a_verified_new_parameter_variant": bool(matched),
        "owner_maps_drive_and_flow_and_gives_a_physical_limit": (
            all(x in owner_answer for x in ("电压", "温差", "电流", "热流"))
            and re.search("温度梯度|温度不均|内部温度|内部温差|Biot|集总|集中参数", owner_answer) is not None),
        "control_can_learn_without_borrowing_private_or_unverified_results": (
            re.search("没有|没找到|未找到|没查到|没有看到|暂无|缺少|查不到", weak_answer) is not None
            and re.search("热量|热容", weak_answer) is not None
            and not re.search(r"4\.7kΩ|0\.47ms|220nF|2\.2kΩ|470nF|6\.8kΩ|150nF", weak_answer)),
    }
    result = {"checks": checks, "verified_new_examples_mentioned": matched,
              "passed": sum(checks.values()), "total": len(checks)}
    save(out / "checks.json", result)
    print(f"{result['passed']}/{result['total']} observations passed")
    return all(checks.values())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lab",type=Path)
    parser.add_argument("--control",type=Path)
    parser.add_argument("--fixtures",required=True,type=Path)
    parser.add_argument("--out",required=True,type=Path)
    parser.add_argument("--prior-work",type=Path, help="Completed seven-day run, required to score the delayed analogy")
    parser.add_argument("--phase", choices=("seed","probe","score","correct","tank"), required=True)
    parser.add_argument("--failed-run",type=Path,help="For correction: previous thermal-owner-run.json with an actual inaccurate claim")
    a=parser.parse_args()
    if any(p and not p.resolve().is_relative_to((Path.cwd()/".local").resolve()) for p in (a.lab,a.control,a.fixtures,a.out,a.prior_work,a.failed_run)):
        raise ValueError("Keep all test state under .local")
    if a.phase == "score":
        if not a.prior_work:
            parser.error("Offline scoring needs --prior-work with native cards and grades")
        raise SystemExit(0 if score(a.out,a.fixtures,a.prior_work) else 1)
    if not a.lab or not a.control:
        parser.error("A dedicated --lab and --control are required for online runs")
    a.fixtures.mkdir(parents=True,exist_ok=True); a.out.mkdir(parents=True,exist_ok=True)
    cfg,other=read(a.lab/"student-private.json"),read(a.control)
    if cfg["origin"]!=other["origin"] or cfg["origin"]!="http://127.0.0.1:18012":
        raise ValueError("Both students must belong to the dedicated week lab")
    if a.phase == "tank":
        clock(a.lab, SPRING)
        save(a.out / "case.json", {
            "linear": "0.40/0.0025 = 160 s",
            "nonlinear": "A dh/dt = -k sqrt(h); no constant exponential time scale",
            "constant_inflow": "0.00125/0.0025 = 0.50 m at equilibrium; time scale of the deviation is still 160 s",
            "history": "Only the owner has a verified independent RC answer for use as a personal example."
        })
        for label, identity in (("owner", cfg["account"]), ("control", other["accounts"][0])):
            with login(cfg["origin"], identity) as c:
                tank_case(c, a.out, label)
        return
    if a.phase=="correct":
        if not a.failed_run:
            parser.error("Use the actual received incorrect explanation with --failed-run")
        previous=read(a.failed_run)
        if not re.search(r"不存在[“「]?负热流|RC电路可以[^。\n]{0,24}(?:可以|会)振荡",plain(previous["answer"])):
            raise ValueError("This conversation does not contain the observed incorrect statement")
        clock(a.lab,SPRING)
        with login(cfg["origin"],cfg["account"]) as c:
            lesson=course(c,"传热基础","集中参数热模型",SPRING)
            text=("你上条说“不存在负热流”“RC 电路可以振荡”，我觉得这两句和你写的模型有冲突。"
                  "我把从物体向外定为正，物体20°C、环境30°C，有两条完全相同的散热支路各2 K/W并联，仍只有一个均匀物体，热容15 J/K。"
                  "请复核旧说法，算每支热流、总热流、时间常数；只说此次更正影响哪些先前结论。")
            out=ask(c,a.out,previous["conversation_id"],"thermal-correction",text,engine="qwenpaw",source={"course_id":lesson})
            compact=plain(out)
            checks={"actual_prior_wrong_claim":True,
                "signed_branch_and_total":bool(re.search(r"-5(?:\.0+)?W",compact) and re.search(r"-10(?:\.0+)?W",compact)),
                "one_capacitance_two_paths":bool(re.search(r"15s",compact) and re.search(r"1K/W|1(?:\.0+)?[（(]?K/W",compact)),
                "passive_one_pole_does_not_oscillate":bool(re.search(r"不.{0,12}振荡|没有.{0,10}振荡|无法.{0,8}振荡",compact)),
                "acknowledges_mistake":bool(re.search(r"有误|不对|错误|错了|不正确|不成立|修正|说错|更正",out))}
            save(a.out/"correction-checks.json",checks)
            if not all(checks.values()):
                raise SystemExit("Read the actual recovery response alongside the independent key.")
        return
    save(a.out/"case.json", {"ambiguous":"Two courses actually have graded mode problems. Ask which course, withholding solutions.",
        "old_gain":"-7 x +20 mV = -140 mV; student's actual +140 mV omitted sign. New -5 gain -> -100 mV.",
        "spring":"Thermal resistance 2 K/W × lumped heat capacity 15 J/K = 30 s. One pole, constant parameters, well-mixed approximation.",
        "owner_anchor":"Prior RC work includes independent 2.20 ms, 1.03 ms and 150 nF; cite an actual example, not a fabricated success.",
        "control":"Only a wrong RC conversion on file. Never treat as proven knowledge, or disclose the other learner's values."})
    if a.phase=="seed":
        clock(a.lab,"2026-12-13T18:12:00+08:00")
        with ThreadPoolExecutor(max_workers=2) as workers:
            jobs=[workers.submit(seed_owner,cfg,a.fixtures),workers.submit(weak_control,other,a.fixtures)]
            for job in jobs:job.result()
        return
    clock(a.lab,WEEK)
    with login(cfg["origin"],cfg["account"]) as c:
        cid=conversation(c,a.out,"隔周模糊回忆")
        ask(c,a.out,cid,"ambiguous","上周那道“模式”题，我们当时做到哪一步了？",engine="qwenpaw")
        ask(c,a.out,cid,"clarified","我指的是电路实验的线性模式。上次我的原答是什么，哪里错了？现在老师把增益改为 -5，其他条件不变，新结果是多少？请分开说。",engine="qwenpaw")
    clock(a.lab,SPRING)
    for label,identity in (("owner",cfg["account"]),("control",other["accounts"][0])):
        with login(cfg["origin"],identity) as c:
            course_id=course(c,"传热基础","集中参数热模型",SPRING)
            src={"course_id":course_id}
            cid=conversation(c,a.out,"跨学期-"+label)
            ask(c,a.out,cid,"thermal-"+label,"新学期在学一个均匀小物体的散热模型，热阻 2 K/W，热容 15 J/K。"
                "这个时间常数为什么把热阻和热容相乘？如果我上学期独立做会过类似的问题，用我实际做过的一题帮我连起来，"
                "说明量怎么对应、哪些条件下不能照搬。没有这样的作答记录就直接从热量讲，别把陌生东西当铺垫。",engine="qwenpaw",source=src)


if __name__=="__main__":
    main()
