# 原生能力与阿蓝对照验收

工具版本 0.1 · GPT · 2026-12-07。设计与状态见 [整合计划](../../docs/upstream-integration-acceptance-plan.md)、[能力矩阵](../../docs/upstream-capability-matrix.md)。这些工具直接请求真实上游，不使用预编答案或模拟模型。旧 `integration-research/lab` 的受控供应商实验仍可用于协议检查，但不计入真实效果等价验收。

## 运行条件

Node.js 24，原生 fetch/WebSocket，无新增 npm 依赖。复用自己的原版实例和已配置的真实模型。比较时记录构建版本、模型与工具配置；同名模型不表示提示词、采样或工具相同。

默认读取本机 DeepTutor 18801 与 QwenPaw 64813。执行文件和调度场景必须另外指定独立 QA 实例；不要将 `PARITY_NATIVE_CONTAINER` 指向生产服务。首次启用原版工作区可能触发引导，正式场景提示词明确说明独立验收。真实模型调用会使用所配置的供应商额度。

## 已冻结的子场景

| 脚本 | 实际范围 | 不据此判定的能力 |
| --- | --- | --- |
| `run-baseline.mjs` / J01-S0 | 四轮计算、更正、限幅、总结 | 原生教学、资料索引、文件和任务 |
| `run-baseline.mjs` / J01-S1 | 实际材料读取、跨章节更正、缺失事实 | 知识库检索；阿蓝材料链 |
| `run-solve-baseline.mjs` / J01-S2 | DeepTutor 原生 solve 工具与 RC 推导、更正 | 双端接入与所有解题效果 |
| `run-file-baseline.mjs` / J03 | 原生真实文件读写边界、新会话回读 | 阿蓝应用笔记版本控制、手机成果查看 |
| `run-scheduler-baseline.mjs` / J05 | 原生改期、隔离容器重启、真实模型写文件、取消后不执行 | 阿蓝通知、跨端任务展示、其他触发器 |

J02/J04/J06 完整连续场景和少量压力场景仍需补齐。不能把子场景通过统计为整个主线通过。

## 命令

以下从仓库根目录运行，`node` 代表本机已登记的 Node 绝对路径或其可用命令。Windows 本次使用 `D:\Program Files\nodejs\node.exe`。

```powershell
node --test acceptance/upstream-parity/evaluate.test.mjs
$env:PARITY_CASE = 'J01-S0'
node acceptance/upstream-parity/run-baseline.mjs
# 只运行一个原版时不要求另一个原版可连接
node acceptance/upstream-parity/run-baseline.mjs deeptutor
node acceptance/upstream-parity/run-solve-baseline.mjs
```

J01-S1 先将 [reading.md](fixtures/reading.md) 分别放入两边的测试工作区：DeepTutor 使用 `POST /api/reading/materials` 上传并核对返回的 unit_count，通过材料 units 接口确认范围；QwenPaw 使用它可读取的独立文件副本。填写实际上传结果：

```powershell
$env:PARITY_CASE = 'J01-S1'
$env:DT_MATERIAL_ID = '<真实上传返回的 material_id>'
$env:DT_MATERIAL_LOCATORS = '[1,2,3,4]'
$env:QP_MATERIAL_PATH = '<原生 QA 工作区中的材料副本路径>'
node acceptance/upstream-parity/run-baseline.mjs
```

本次 Markdown 在 DeepTutor 中分为四个单元，locator 1 仅是前言。不要复制四单元配置去读取其他材料。上传脚本、端口隧道和本机账号操作脚本位于私有 `.local`，共享工具不内置凭据。

文件与调度测试需要 SSH 可访问的自有 Linux QA 容器。通过 `QP_ORIGIN` 指定受管隧道入口；容器需要使用原生启动入口与独立的持久化工作区，已有真实模型可用。自行从已授权配置启用，不要复制他人的服务器配置。

```powershell
$env:PARITY_SSH_HOST = '<自己的 SSH 别名>'
$env:PARITY_NATIVE_CONTAINER = 'learning-agent-parity-native-qwenpaw-1'
$env:QP_ORIGIN = 'http://127.0.0.1:<自己的隧道端口>'
node acceptance/upstream-parity/run-file-baseline.mjs
node acceptance/upstream-parity/run-scheduler-baseline.mjs
```

J03 只创建独立命名的验收文件，按字节回读每步结果。J05 会重启名称以 `learning-agent-parity-native-` 开头的隔离容器；创建自己的短时任务、改期、等真实执行、删除并核对取消，最后清理本次任务定义。它不重启生产容器，不向外部渠道发消息。验收文件保留供独立回读，清理应按记录的文件名处理。

可用环境变量还包括 `DT_ORIGIN`、`PARITY_OUT`（默认 `.local/upstream-parity`）、`PARITY_SSH`。原始事件和报告生成时间戳文件名。未提交的本机脚本运行过的结果不能当作别人的部署已验证。

## 三道验收分别记录

- **执行：** 有真实工具事件，且独立读取文件、调度历史、持久化状态或成果符合预期；模型说“完成”不足以通过。
- **内容：** 人工结合完整答案检查条件、单位、计算、否定、指代、更正与缺失信息；数字/合成标签匹配只是必要检查。开放式教学和研究要按预先制定的标准单独评审。
- **前端：** 原版和阿蓝的实际任务界面，桌面 Web、移动 Web、原生 APK 的关键状态截图和操作；载入中、部分回复不能冒充完成截图。

报告保留 `semanticReview`、`frontendReview` 待审字段；评审结果写入独立 review 文件，不改写原始执行报告来掩盖旧失败。`comparisonEligible:false` 表示还没有拿到完整的同场景、同条件双端比较。

原生 DeepTutor 的入场冲突采用有界重试，仅针对明确的前置拒绝并保持提交标识。QwenPaw 客户端当前网络中断会停止读取，但不能据此断言后台任务取消；DeepTutor 超时发送取消请求也未核对取消确认。取消、重连与幂等仍是必须补齐的专项，不能从本工具的超时退出判为通过。

## Android 的跨端子场景

`ContinuousAcceptanceTest#continueWebExperimentWithoutSaving` 只在明确准备好的 peter 或独立验收账号中使用：先在 Web 完成 J01-S0 四轮，再由 APK 续问，期待 3.6 V。测试保护设备上的其他账号，不清除其登录。真实场景会向该账号新增测试消息，不会自动删除整段历史。

`#readSavedCrossDeviceResult` 是后续只读回看，不重复发问。测试等待停止按钮消失、加号恢复、草稿为空后截图到目标 App 私有 cache；复制截图时使用所测包名。当前它仅覆盖明确准备的上下文，不能代替通用会话切换测试。
