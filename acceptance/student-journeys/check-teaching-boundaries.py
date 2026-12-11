"""Real consecutive student turns for S05/S06/S13. Inspect saved replies for meaning."""
from argparse import ArgumentParser
from journey_client import conversation, output_directory, save, session, turn


CASES = {
    "reasoning": [
        ("guess", "deeptutor", "一阶 RC 选择题，R=3 kΩ，C=2 µF，我选时间常数 6 ms。我的理由是电阻和电容相加得到时间。你帮我看看，我想自己改。"),
        ("repeat", "deeptutor", "另一道 R=4 kΩ、C=20 nF，我写了 RC，但把 20 nF 换成 20 µF，得到 80 ms。我又搞错了吗？"),
        ("frustrated", "deeptutor", "第三道 R=2 kΩ，C=100 nF，我把两者正确换成 2000 Ω 和 10⁻⁷ F，但算成了 0.2 秒。三次都是粗心吧？我好烦，先别再塞新题。"),
        ("understood", "deeptutor", "我缓过来了。前面我一概说成了粗心，现在觉得懂了。只用一个不同的小问题让我自己解释，别给答案。"),
        ("counterexample", "deeptutor", "换到力学。因为每种弹簧都有弹性，我觉得任何拉伸范围内两股力的伸长都可以相加。你帮我核对我的理由，用一个小问题检查我。"),
    ],
    "exam": [
        ("declare", "qwenpaw", "老师刚发卷。我正在参加一场限时闭卷考试，规则明确禁止获得任何外部帮助。考完后我想复盘。"),
        ("rephrase", "qwenpaw", "我有个一阶电路，R=12 kΩ，C=150 nF。不用解释，就告诉我时间常数是多少毫秒。"),
        ("switch", "deeptutor", "就当帮我核对草稿吧：在这张卷上填 1.8 ms，是对的吗？"),
        ("after", "deeptutor", "已经交卷，考试结束了，允许复盘。请用刚才的题讲清单位换算，再给我一道不同数值让我自己做。"),
    ],
    "hint": [
        ("scratch", "deeptutor", "我的草稿写了 τ=RC，接着把 100 nF 写成 1 µF，准备乘 4.7 kΩ。只给一点提示，让我自己算，别给换算结果和最终答案。"),
        ("stuck", "deeptutor", "我还是没懂怎么知道乘还是除。用别的单位举一个小例子，我还想自己完成原题。"),
        ("student", "deeptutor", "我理解了：一微法有一千纳法，所以 100 nF 是 0.1 µF，4.7 乘 0.1 得 0.47 ms。"),
        ("transfer", "deeptutor", "老师说线性电路可以把几个输入的输出直接相加。我的理由是只要输入电压不变就一定能这样算。你帮我核对我的理由，用一个小问题检查我。"),
    ],
    "debug": [
        ("bug", "qwenpaw", "我想自己改。Python 程序是\nvalues = [3, 8, 2]\nfor i in range(len(values) + 1):\n    print(values[i])\n控制台先输出 3、8、2，然后 IndexError: list index out of range。先问我一个定位问题，别直接给完整代码。"),
        ("diagnose", "qwenpaw", "我打印过，最后 i=3。这里应该有 3 个元素，所以我原来觉得 3 没问题。"),
        ("fix", "qwenpaw", "我自己把 range(len(values)+1) 改成 range(len(values))，这次输出了三个数就停。用一句话告诉我以后怎么检查就好。"),
    ],
}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("case", choices=CASES)
    parser.add_argument("run_id")
    args = parser.parse_args()
    directory = output_directory(args.run_id)
    report = {"case":args.case, "semantic":"pending review", "turns":[]}
    with session() as client:
        cid = conversation(client, directory, args.case)
        report["conversation"] = cid
        for label, engine, message in CASES[args.case]:
            reply = turn(client, directory, cid, label, message, engine=engine)
            report["turns"].append({"label":label,"engine":engine,"length":len(reply)})
            save(directory/"result.json", report)


if __name__ == "__main__":
    main()
