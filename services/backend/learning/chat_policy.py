"""Resolve explicit student preferences for this turn only."""
import re

_METHODS = {"feynman":"费曼", "socratic":"苏格拉底"}


def declined(text, method):
    return method in _METHODS and bool(re.search(
        r"(?:不要|别|不再|不用|取消|退出|停止|结束)[^，。！？,!?]{0,6}"+_METHODS[method],text))


def requested_method(text):
    for name, pattern in _METHODS.items():
        if declined(text,name):
            continue
        # A question *about* a method and an instruction to use it on a
        # question ("请用费曼式讲讲什么是电压") have different intent.
        if re.search(r"(?:介绍一下|什么是|了解|讨论|如何用|怎么用)[^，。！？,!?]{0,5}"+pattern+
                     "|"+pattern+r"(?:式|学习法|提问法)?(?:是什么|有何区别)",text):
            continue
        if re.search(r"(?:按|用|切换到|改成|换成|试试|来一轮|开启|开始|采取|请)[^，。！？,!?]{0,5}"+pattern+r"|^"+pattern+r"(?:式|学习法)(?:来|教|引导|提问|讲|学)",text):
            return name
    return None


def direct_solution(text):
    return (not re.search(r"(?:不要|不用|别|不想|不需要|无需|不必)[^，。！？、,;；!?\n]{0,9}(?:答案|解法|解答|推导|过程|直接给|讲解)",text)
            and bool(re.search(r"(?:直接|完整|详细|全部).{0,9}(?:答案|解法|过程|解答|推导|讲解|解题步骤)|(?:退出|停止|结束|跳过).{0,4}(?:引导|提问|追问)",text)))


def apply(body):
    if body.capability != "chat" or body.config.get("study") or body.config.get("speaking_practice"):
        return body
    method = requested_method(body.text)
    if direct_solution(body.text):
        return body.model_copy(update={"help_level":"deep", "method":None,"method_state":None,
            "config":{**body.config,"auto_route":False}})
    if method or declined(body.text,body.method):
        return body.model_copy(update={"method":method,"method_state":body.method_state if body.method==method else None,
            "config":{**body.config,"auto_route":False}})
    return body
