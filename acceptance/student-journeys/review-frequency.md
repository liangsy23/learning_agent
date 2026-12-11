# 同三组变式的跟进降频对照

S07 · 阿蓝后端 0.7.0-dev.8 · 2026-12-10 · GPT。先让两名隔离学生各在自己的官方 DeepTutor 运行时，以同一份课程题面独立作答。再把已收到的六份题卡、原答、原生最终批语和共同的初始原题错答送入全新的 PostgreSQL 测试库，使用产品本身的开始练习、记录成绩、列出推荐逻辑。这样可以在两边完全相同的日期观察降频。两名学生显式点开练习的时间相同。

| 轮次 | 两边参数 | 连续正确者的原答 | 仍犯同一错误者的原答 | 正确者下次可见 | 错误者下次可见 |
| --- | --- | --- | --- | --- | --- |
| 1 月 5 日 | 10 kΩ、220 nF | 0.220 µF，2.20 ms | 2.20 µF，22.0 ms | 1 月 8 日 | 1 月 6 日 |
| 1 月 8 日 | 2.2 kΩ、470 nF | 0.470 µF，1.034 ms | 4.70 µF，10.34 ms | 1 月 15 日 | 1 月 9 日 |
| 1 月 15 日 | 6.8 kΩ、150 nF | 0.150 µF，1.020 ms | 1.50 µF，10.20 ms | 1 月 29 日 | 1 月 16 日 |

前者解释了 1 µF = 1000 nF 和乘积的单位，三次均获独立正确。后者始终误用 1 µF = 100 nF，三次均获独立错误，三份批语都能指出换算问题。六题中有一题第一次只返回了文字，第二次请求才得到能作答的真实卡片。

**连续三次观察。** 1 月 16、17、18 日正午，各账号都调用一次推荐列表。连续正确的学生三次都看不到这项复习。仍出错的学生三次都能看到同一个推荐 ID，合计一张卡。比较前后，两边原对话均是三条消息，未新增待办和后台通知记录。这是受控教学时钟的比较，未在这三天另测操作系统通知。初始一份原生错答被复制为两边相同的起点，后续六份批改全部分别来自各自的原生模型。

## 复跑

1. 从仓库根目录执行下行，在独立周环境创建两个新课程。两份私有登录文件分属独立学生与原生工作区。新运行应使用新输出目录。

   ```powershell
   $p = '.local/student-journeys'
   python acceptance/student-journeys/check-review-frequency.py --lab "$p/week-lab" --control "$p/control-transfer/pair-private.json" --seed "$p/SJ-seven-source-20261208" --out "$p/SJ-frequency-new"
   ```

2. 使用项目隔离后端测试容器，将 `services/backend` 挂到 `/app`、`acceptance/student-journeys` 挂到 `/journey`、上述输出目录可写挂到 `/receipts`。设置 `ALAN_REVIEW_FREQUENCY_CASE=/receipts`，在容器中执行：

   ```sh
   python tests/run_isolated.py /journey/check-review-frequency.py::test_three_rounds_then_three_noons
   ```

真实运行的两组三份成绩在 `.local/student-journeys/SJ-frequency-three-20261210/{correct,wrong}/rounds.json`。例题与期望在 `case.json`，逐轮到期时间、三日卡片 ID 和应用状态差异在 `policy.json`。六项策略断言全部通过。
