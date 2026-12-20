"""Read instructions from the current student turn, never the attached material."""
import os
import re
import unicodedata

VISUAL = re.compile(r"(?:画|做|生成|制作|绘制|给我).{0,14}(?:可视化|交互.{0,6}(?:图|演示)|滑块.{0,3}(?:图|演示)|动态.{0,3}演示)")
RESEARCH = re.compile(r"(?:帮我|请|做|来|需要).{0,12}(?:深度研究|深入调研|深度调研|系统调研|研究报告)")
PRACTICE = re.compile(
    r"(?:出|编|生成|设计|给(?!我?(?:讲|看|分析|解释|解答|解读|检查|说说|批改))我?|来|我要|想做|想练|换)(?!了|过)[^,。?!\n]{0,18}"
    r"(?:题.{0,5}(?:考我|让我|练习|测试)|练习题|变式(?:题)?|选择题|单选(?:题)?|小测|[道个]题)"
    r"|(?:考考我|考我|测测我|抽查我)(?:一下|这[页章段]|这一[页章段]|一[下遍]|几[道题]|[两一二三四五六七八九十\d]+[道题]|吧|呀|$|[，,。？！!?\s])"
    r"|(?:再来|再出|再练|换|追加|补上?)\s*[一两二三四五六七八九十\d]+\s*道"
    r"|(?:^|[ ,。!]|请|给我|帮我|就这页|按这页)(?:来|出|编)\s*[一两二三四五六七八九十几\d]+\s*(?:道(?:题)?|题)(?=$|[ ,。!吧呀])"
    r"|(?:^|[ ,。!]|请|给我|帮我|这页|开始)(?:出题|抽查一下|测一下我)(?=$|[ ,。!吧呀考])")
QUOTED = re.compile(r'```[\s\S]*?```|`[^`]*`|“[^”]*”|《[^》]*》|「[^」]*」|‘[^’]*’|"[^"\n]*"|^>.*$', re.M)
# Check for a retraction before dropping individual prohibitions. A request
# quoted as an example is not permission to run a learning tool.
DISCUSSION_OR_STOP = re.compile(
    r"(?:只是|仅仅是|就是)在?(?:举(?:个|一个)?例|打个比方|示范|假设)"
    r"|(?:^|[,。:;!?\n])\s*(?:比如(?:说)?|例如|举个例子|打个比方)(?=[,:\s]|$)"
    r"|(?:并)?不是(?:要|让|叫|请)(?:你|阿蓝)"
    r"|(?:^|[,。:;!?\n])\s*(?:那就|那|还是|先)?(?:算了|不用了|不必了|不要了|别了|不做了|不出了|别做了|停下)"
    r"(?:吧|啊|哈)?\s*(?=$|[,。;!?\n])")
# A bare 别 may negate an action. Inside 判别、区别、识别、类别、分别
# it is part of the subject. “这部分别出题” still forbids a quiz.
DONT = r"(?:(?<![判辨鉴识区类差性级特个分])别|(?<=部分)别)"
HIDE_SOLUTION = re.compile(
    r"(?:先)?(?:" + DONT + r"|不要|不用|无需)(?:直接|提前|告诉我|给我|给|说|讲|显示|透露|展示|公布|揭晓|附|看)*"
    r"(?:答案|解析|剧透|提示|讲解|结论|解法)"
    r"|(?:先)?(?:" + DONT + r"|不要|不用|无需)(?:直接|提前)?(?:告诉我|说出来|揭晓)(?=\s*[,。;!?\n]|$)")
NO_EXECUTION = re.compile(
    r"^(?:暂时|只是问|我想问|如果|假设|假如|要是)|(?:能不能|可以|能否).{0,4}(?:做什么|干什么)"
    r"|(?:先|暂时|现在)?(?:" + DONT + r"|不要|不用|无需|不必|不想|禁止|不需要|不准|莫).{0,9}"
    r"(?:出题|[发给做出编画].{0,10}题|考我|考考我|测我|动手|执行|生成|启动|做研究|开始|画图|画.{0,5}图谱)"
    r"|(?:先|仅|只)(?:要|给我|给|列|做|写|看|说|讲|想|讨论|了解|问)*.{0,4}(?:(?<!复习)(?<!考前)提纲|大纲|定义|思路|计划|怎么|能不能)"
    r"|(?:可不可以|能不能|会不会|是否可以|能否|能做吗|能出题吗|可以.{0,16}[吗么][?？]?$)"
    r"|(?:怎么|如何).{0,8}(?:出题|给我出|画图|做研究|生成)|翻译|转述|老师(?:说|问|让|要考)|这句(?:话)?(?:是|什么|怎么)"
    r"|(?:暂缓|取消|先停|先等等|先别|先不做|稍后再|只是问)")
OTHER_TYPE = re.compile(r"简答|问答题|多选|判断题|填空|大题|推导题|解答题|编程题|证明题|非选择|不要(?:出)?(?:单选|选择)")
WORKED_SHORT = (r"(?:那|先|再|请|想)?(?:带我|用|来|给我|换|看|举|讲)(?:做|看|讲|来|举)?"
                r"(?:个|一个|道|一道)?(?:同类|类似|典型)?例题(?:带我做|试试|吧|讲讲|看看|练练|讲一下|来讲)?")
COUNT = re.compile(r"([一二两三四五六七八九]?十[一二三四五六七八九]?|[一二两三四五六七八九几]|\d{1,5})\s*(?:道|题)")

SKILLS = {
    "graph": re.compile(r"(?:整理|生成|画|做|制|列|给我|来[一张个]|梳理|转成|变成|建|变为|整理成).{0,18}(?:知识图谱|知识图|思维导图|概念图|关系图|图谱)|^(?:知识图谱|思维导图)$"),
    "contrast": re.compile(r"(?:帮我|请|做|列|画|给|整理|区分|比较|对比|辨析).{0,20}(?:辨析|对照表|对比表|异同|区别|区分|易混点)|(?:总|老|经常|一直)(?:是)?(?:分不清|混淆)"),
    "worked": re.compile(
        r"(?:带我|教我|陪我|举|来|给我|用|请|讲|做|拆|演示|找|看|想学|换).{0,22}(?:道|个|组|典型|分步|计算)?例题"
        r"|(?:分步|一步步|拆开|逐步|一步一步|按步骤|分几步).{0,9}(?:带我算|讲解这道题|做这道题|拆解这道题|解题)"
        r"|(?:这道题|下面这题|例题).{0,8}(?:一步步|一步一步|逐步|分步|拆开)(?:讲|分析|解|算|推|做)"),
    "flashcards": re.compile(r"(?:做|制作|生成|整理|提取|来|给|变成|转成|出|制成).{0,18}(?:记忆卡|回忆卡|闪卡|背诵卡|单词卡|flashcards?)", re.I),
    "lab": re.compile(r"(?:检查|核对|查查|看看|分析|找出|找找|查一下).{0,14}(?:实验(?:数据|报告|记录)|测量数据|异常值|表格.{0,5}(?:缺测|数值|数据|异常))|(?:实验数据|实验记录).{0,14}(?:核对|检查|异常|漏了|缺了)"),
    "review": re.compile(r"(?:帮我|整理|列|生成|做|写|来|给我|提炼|归纳).{0,16}(?:复习提纲|考前速记|考前提纲|复习清单|考试重点|考点清单|期末考点)"),
    "layers": re.compile(r"(?:分[三3]?层|[三3]层|由浅入深|从直觉到).{0,12}(?:讲|解释|理解|说明|拆解)|(?:用|来).{0,6}三层学习法"),
    "socratic": re.compile(r"(?:用|按|来|引导|通过|请).{0,9}苏格拉底|(?:一步步|逐步|只用提问|通过提问).{0,6}(?:追问|引导我|问我)"),
}


def enabled(name):
    return os.getenv("ALAN_" + name, "true").strip().lower() not in ("false", "off", "0")


def explicit_skill(text):
    request = instruction(text)
    if not request or re.search(r"(?:" + DONT + r"|不要|不用|不想|无需|不必).{0,10}(?:做|整理|画|对比|生成|用|制作|列|给|检查|出|引导)", request):
        return None
    matched = [kind for kind, pattern in SKILLS.items() if pattern.search(request)]
    # One fixed-format activity cannot replace a multi-part request. Let
    # ordinary chat handle the original instructions, with the same evidence.
    if not matched:
        return None
    if len(matched) > 1:
        clauses = re.split(r"[,。;!?\n]|然后|并且|并|再|同时", request)
        if sum(any(SKILLS[kind].search(clause) for kind in matched) for clause in clauses) > 1:
            return None
    if matched[0] == "lab" and not csv_audit_request(request):
        return None
    return matched[0]


def csv_audit_request(request):
    """The deterministic lab card can only check data quality."""
    return bool(re.fullmatch(
        r"(?:请|帮我|给我|麻烦|再|仔细|直接|先)*(?:检查|核对|查看|找出|查一下|看看)(?:一下)?"
        r"(?:这[份张组个]|附件|表格|里面|里|中|的|我|这次|\s)*(?:实验数据|测量数据|实验记录|数据|表格)"
        r"(?:中|的|里|是否|有没有|有无|有|存在|缺测|缺失值?|异常值?|重复|空值|和|及|、|\s)*吗?[。.!！?？]?", request))


def instruction(text):
    request = QUOTED.sub(" ", unicodedata.normalize("NFKC", text)).strip()
    request = re.split(r"(?:以下(?:是|为)?|附上|原文|课件(?:内容)?|资料|素材|摘录|选段|材料|笔记内容)\s*[:\n]", request, 1)[0].strip()
    if DISCUSSION_OR_STOP.search(request):
        return ""
    # A request to keep the solution hidden authorizes asking the question.
    request = HIDE_SOLUTION.sub("", request)
    # A prohibition applies to its own action. Keep a separate, affirmative
    # clause ("只画图谱，别出题"), never lift a general stop or a quotation.
    blocked = set()
    kept = []
    for clause in re.split(r"[,。!;\n]+", request):
        m = re.search(r"(?:" + DONT + r"|不要|不用|无需|不必|不想|禁止|不需要|不准|不做|不出|不画|不考(?!虑)|不练|莫)", clause)
        if m:
            target = clause[m.start():]
            denied = set()
            if re.search(r"(?:出|练|做|编|给).{0,8}题|选[择项]题|单选|考(?:考)?我|测测?我|小测|练习", target):
                denied.add("quiz")
            for kind, nouns in (
                ("graph", r"图谱|画图|导图|知识图|关系图|概念图"),
                ("flashcards", r"闪卡|记忆卡|背诵卡|单词卡"),
                ("worked", r"例题|分步算|分步讲|拆开讲"),
                ("review", r"复习提纲|复习清单|考点清单|考前提纲"),
                ("socratic", r"苏格拉底|引导我|追问"),
                ("layers", r"分[三3]?层|[三3]层|由浅入深"),
                ("contrast", r"对照表|对比表|易混点|辨析"),
                ("lab", r"检查实验|核对实验"),
            ):
                if re.search(nouns, target):
                    denied.add(kind)
            if denied:
                blocked.update(denied)
                clause = clause[:m.start()]
        kept.append(clause)
    request = ",".join(kept).strip(", ")
    if any((PRACTICE if name == "quiz" else SKILLS[name]).search(request) for name in blocked):
        return ""
    return "" if NO_EXECUTION.search(request) else request


def question_count(text, requested=None):
    if type(requested) is int and requested > 0:
        return requested
    if re.search(r"先.{0,3}一道|一次一[道题]|一道一道|逐题", text):
        return 1
    match = COUNT.search(re.sub(r"第\s*(?:[一二两三四五六七八九十]+|\d+)\s*(?:道|题)", "", text))
    if not match:
        return 1
    token = match[1]
    if token.isdecimal():
        return int(token)
    digits = dict(zip("一二两三四五六七八九几", [1,2,2,3,4,5,6,7,8,9,3]))
    tens, unit, ones = token.partition("十")
    return digits.get(tens, 1) * 10 + digits.get(ones, 0) if unit else digits[token]


def explicit_capability(text):
    request = instruction(text)
    if not request:
        return None
    for pattern, capability in ((VISUAL, "visualize"), (RESEARCH, "deep_research"), (PRACTICE, "deep_question")):
        if pattern.search(request) and not (pattern is PRACTICE and OTHER_TYPE.search(request)):
            return capability
    return None
