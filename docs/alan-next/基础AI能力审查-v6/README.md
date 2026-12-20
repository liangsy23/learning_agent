# 阿蓝 v6 基础 AI 能力审查

2026 年 12 月 16 日 · GPT · 基线 `08e9ae0` · 审查 v1

**[打开交互报告](审查报告.html)**　[脱敏结果与原始合成回答](evidence.json)　[隔离复现](#复现方法)

## 最影响使用的结论

你发出的课件共 34 页，程序已经索引了全部 34 页。进入这次原生会话的只有头 3 页的 543 个字，原文件、原图都没随问题送入。原生对话记录和任务事件里都没看到本轮再调用工具。模型说自己只看到 3 页，与记录吻合。它后面按常见章节补写的部分，不能当作已经核过原课件的内容。

同一个线上默认聊天模型 `deepseek-flash`，通过它自己的文件接口，读到了合成课件第 1、17、34 页分散的事实，能讲清两次变更，也读出了附件里的矢量图和表格末尾。**先把原始资料、原始问题和可追溯的输出留给模型。** 把搜索、OCR、计算、出题做成模型按需调用的能力。最有价值的应用逻辑是验证权限、提供证据、准确计算、保存结果和控制副作用。

本次是审查。新增文档、复现实验和日志。没有修改学习产品、发布服务、更新客户端或更改用户资料。测试没有把真实课件再次提交给模型。

### 现场还原

| 证据 | 结果 | 能确认什么 |
|---|---|---|
| 12 月 16 日 17:15:27（北京时间）这一轮 | 普通 QwenPaw 聊天，3,466,803 字节，索引完成，34 个非空页，4,187 个正文字符 | 原始 PDF 已在服务端，索引没有停在第 3 页 |
| 只读比对原生消息和取材重放 | 原生用户消息共 3,008 字符，只有一个文本块。附件部分逐字匹配，三段各 208、180、155 字符 | 3/34 页，占 8.82%。543/4,187 字符，占 12.97%。指令等其他内容不算课件正文 |
| 附件准备与工具记录 | 此文本块中无原文件编号。没有原图块、没有后续工具事件 | 已核实到阿蓝发出的原生用户消息。未捕获供应商内部系统提示或全部历史 |
| 相同问题重放 15 份 PDF | 11 份索引完成，4 份部分完成。15 份都只选 3 页，其中 11 份恰好是第 1 至 3 页 | 同一账号有索引正文的 PDF，一次一份。仅运行准备材料的函数，未把资料库发到模型端 |
| 这 15 份的覆盖 | 45/1,904 个非空索引页，8,250/561,860 个索引字符，原图 0 个 | 合计页数占 2.36%，正文占 1.47%。每份分别计算的中位数是 5.00% 和 5.58%。这是输入覆盖，不能当成回答准确率或 15 次真实失败 |

[附件打包](../../../services/backend/learning/chat_attachments.py#L23)每份文件单独调用[搜索摘录](../../../services/backend/learning/library_search.py#L153)，挑 3 个得分最高的片段，各取最多 2,400 个字符。同分优先靠前的页。用户泛问整份内容时也沿用这一选择。显式加附件时[常规自动检索](../../../services/backend/learning/agent_api.py#L235)不再启动。界面下载原件和模型能读到原件是两条独立路径。

消息记录里仍有附件编号，普通对话有机会通过历史工具取回编号，再借助读页工具补读。[保存附件](../../../services/backend/learning/agent_store.py#L255)、[取回历史](../../../services/backend/learning/learning_tools.py#L90)和[按页读取](../../../services/backend/learning/workspace.py#L805)都存在。单独问第 34 页也确实能命中。这一轮没有发生补读，不能把可能补读等同于已经读全。

### 同模型对照

| 任务 | 现有输入或程序结果 | 给足材料后的实测结果 |
|---|---|---|
| 合成 34 页 PDF 通讲，通知在首、中、尾三次变化 | 只说出 K9、06:35，让用户另发修改通知 | 文件接口讲对 K9 06:35、T4 07:12、最终 T4 07:47 和票号 HET-893。无印刷页码也能找回第 17 和 34 页原文 |
| 另一份 34 页 PDF，找出所有校验码 | 只见 BK3J7U | 正文全传和文件接口均找齐 BK3J7U、QA29VP、ZS807D |
| 同时核对第 17、34 页 | 两页都说缺失 | 两个值和页码对应正确 |
| 第二页只有矢量图形 | 只有第 1、3 页的文字 | 补实际页面渲染图以及原生图文解析都识别出蓝色正方形 |
| Markdown 最后一行、CSV 尾值、Excel A2 | 前两项缺失。Excel 在取材层不可读 | 分别读到 END_LM93HF、R7F37 和 TAIL_117。给 Markdown 问题加入 END_ 关键词时，旧搜索也能命中 |
| 4 行 CSV，分别求拟合与均值 | 两次本地结果完全相同，直接返回列极值，未进模型 | 同款模型按两个请求分别算出 y = 3x + 2 和均值 9.5 |
| 逐字保留引用 | 模型输出的 [p. 34] 和 [pp. 4-5] 被交付前清洗移除 | 清洗前两次都保留。部分代码和真正的 Markdown 链接有保护 |
| 用户要答案、要英语 | 某些匹配会插入反向指令 | 三个对照仍完成原始任务，故列为观察项 |

同模型结果有两种来源。第一组在同一个模型客户端中替换初始材料，尽量保持其他提示一致。第二组是供应商原生文件能力测试，直传合成原件，使用相同的用户问题，不含阿蓝额外的系统、历史和工具。两组都能验证能力边界。它们不能预测所有生产会话的准确率，也不能证明真实课件的每一个公式都会识别正确。

[DeepSeek 文件解析](https://api-docs.deepseek.com/zh-cn/guides/document_parsing/)和[文件管理](https://api-docs.deepseek.com/zh-cn/guides/files_api/)说明文档要先上传再用文件编号引用。实测直接内嵌 PDF 得到 HTTP 400，指定文件编号成功。普通文字解析不保留图，图文解析也可能漏图。保留本地按页渲染和可核对页码。接口的留存和计费方式与当前摘录不同，接入时须遵守用户的外发选择，明确过期并按任务结束清理。

## 28 项清单

按可独立修正、能单独验收的行为归并，跨端共用的同一规则只计一次。12 项先修，14 项随后处理，2 项观察。此计数是工程分类，不能读作 28 个线上事故。1 项现场核实、7 项主要依据是同模型对照、20 项主要依据是隔离复现。观察项分别涉及提示冲突、多段正式回复。界面里的报告可按优先级、范围和证据筛选，每项都有用户影响、成立条件、改法、验收和源文件位置。

| 编号 | 领域 | 顺序 | 证据 | 用户看见的问题 | 首要检查位置 |
|---|---|---|---|---|---|
| 01 | 文件 | 先修 | 现场 | [整份课件被当成三段搜索结果](审查报告.html#item-01) | [chat_attachments.py 21-77](../../../services/backend/learning/chat_attachments.py#L21) |
| 02 | 文件 | 先修 | 对照 | [明确指定两页，结果两页都没给](审查报告.html#item-02) | [library_search.py 165-171](../../../services/backend/learning/library_search.py#L165) |
| 03 | 文件 | 随后处理 | 复现 | [上传后立刻发问，有些文档取不到正文](审查报告.html#item-03) | [library_search.py 164-180](../../../services/backend/learning/library_search.py#L164) |
| 04 | 文件 | 先修 | 对照 | [有图没字的 PDF 页面会消失](审查报告.html#item-04) | [library_index.py 87-102](../../../services/backend/learning/library_index.py#L87) |
| 05 | 文件 | 随后处理 | 复现 | [Office 的页眉、讲者备注和纯文本的缩进会丢失](审查报告.html#item-05) | [library_index.py 35-43](../../../services/backend/learning/library_index.py#L35) |
| 06 | 文件 | 随后处理 | 对照 | [CSV、代码和日志只传前 6,000 字符](审查报告.html#item-06) | [chat_attachments.py 50-65](../../../services/backend/learning/chat_attachments.py#L50) |
| 07 | 文件 | 随后处理 | 对照 | [上传成功不代表正文可用](审查报告.html#item-07) | [Assistant.tsx 516-517](../../../apps/web/src/Assistant.tsx#L516) |
| 08 | 文件 | 先修 | 复现 | [多图超过预算，换个顺序就会漏掉不同的图](审查报告.html#item-08) | [chat_attachments.py 21-45](../../../services/backend/learning/chat_attachments.py#L21) |
| 09 | 文件 | 先修 | 复现 | [同一张照片换个入口就可能看不到原图](审查报告.html#item-09) | [chat_attachments.py 23-45](../../../services/backend/learning/chat_attachments.py#L23) |
| 10 | 检索 | 随后处理 | 复现 | [说出两份文件名却只认较长的那个](审查报告.html#item-10) | [agent_knowledge.py 136-178](../../../services/backend/learning/agent_knowledge.py#L136) |
| 11 | 检索 | 先修 | 复现 | [聊天接受 16,000 字，知识库接口在 2,001 字时拒绝](审查报告.html#item-11) | [agent_api.py 59-70](../../../services/backend/learning/agent_api.py#L59) |
| 12 | 检索 | 随后处理 | 复现 | [跨文件检索会漏掉候选，问题尾部的关键词也可能消失](审查报告.html#item-12) | [agent_knowledge.py 174-178](../../../services/backend/learning/agent_knowledge.py#L174) |
| 13 | 检索 | 先修 | 复现 | [学习工具再次裁剪材料，后面的文件被挤掉](审查报告.html#item-13) | [study_skills.py 338-368](../../../services/backend/learning/study_skills.py#L338) |
| 14 | 检索 | 随后处理 | 复现 | [课堂整理每一批都只看课件前 40 页](审查报告.html#item-14) | [class_worker.py 22-48](../../../services/backend/learning/class_worker.py#L22) |
| 15 | 任务理解 | 先修 | 对照 | [让阿蓝算拟合或均值，得到的都是极值表](审查报告.html#item-15) | [study_skills.py 387-405](../../../services/backend/learning/study_skills.py#L387) |
| 16 | 任务理解 | 先修 | 复现 | [中文题数会被读成最后一位](审查报告.html#item-16) | [learning_intent.py 39-44](../../../services/backend/learning/learning_intent.py#L39) |
| 17 | 任务理解 | 随后处理 | 复现 | [多项要求常被压成一个固定动作](审查报告.html#item-17) | [learning_intent.py 44-68](../../../services/backend/learning/learning_intent.py#L44) |
| 18 | 任务理解 | 随后处理 | 复现 | [用户要 20 张闪卡，单次结果最多容纳 8 张](审查报告.html#item-18) | [study_skills.py 57-70](../../../services/backend/learning/study_skills.py#L57) |
| 19 | 任务理解 | 先修 | 复现 | [一句话跟进可能把“不要提醒”读成“提醒我”](审查报告.html#item-19) | [schedule_intents.py 59-125](../../../services/backend/learning/schedule_intents.py#L59) |
| 20 | 任务理解 | 随后处理 | 复现 | [消息底部“下一步”主要由前端猜](审查报告.html#item-20) | [studyUI.ts 35-39](../../../apps/web/src/studyUI.ts#L35) |
| 21 | 上下文 | 随后处理 | 复现 | [同一条对话，换引擎后旧条件可能看不到](审查报告.html#item-21) | [agent_worker.py 46-64](../../../services/backend/learning/agent_worker.py#L46) |
| 22 | 上下文 | 随后处理 | 复现 | [提到偏好或学习计划，模型可能失去部分工具](审查报告.html#item-22) | [agent_memory.py 18-29](../../../services/backend/learning/agent_memory.py#L18) |
| 23 | 上下文 | 观察 | 对照 | [用户刚说要答案，程序又要求不说答案](审查报告.html#item-23) | [agent_worker.py 115-127](../../../services/backend/learning/agent_worker.py#L115) |
| 24 | 交付 | 先修 | 对照 | [模型写对了页码，交付时又被删除](审查报告.html#item-24) | [reply_style.py 30-40](../../../services/backend/learning/reply_style.py#L30) |
| 25 | 交付 | 随后处理 | 复现 | [文件已经生成，聊天页未必拿到下载入口](审查报告.html#item-25) | [agent_files.py 51-68](../../../services/backend/learning/agent_files.py#L51) |
| 26 | 交付 | 观察 | 复现 | [多条助手消息只取最后一条有正文的消息](审查报告.html#item-26) | [agent_native.py 332-354](../../../services/backend/learning/agent_native.py#L332) |
| 27 | 上下文 | 随后处理 | 复现 | [长题还没到模型，就先碰到输入框上限](审查报告.html#item-27) | [agent_api.py 59-80](../../../services/backend/learning/agent_api.py#L59) |
| 28 | 检索 | 先修 | 复现 | [课堂“补一步”把超长页说成没有推导](审查报告.html#item-28) | [workspace.py 233-262](../../../services/backend/learning/workspace.py#L233) |

## 建议的改动顺序

1. **完整交付资料**。上传保留原件和授权。每个附件有可读取的引用、总页数、正文和图形可见范围。可直接读全文就读全文。长文件可分批通读，按页补查，有遗漏就标明。整份讲解、点查、文档对照共用这套资料，不能由用户先猜出关键词来证明某页存在。
2. **减少替用户做的决定**。保留一句话的原始目标。搜索、计算、制卡、画图、安排任务是可组合的动作。规则核验时间、题目归属、计算和权限。把题数与单次展示量分开。让模型提出可选的下一步，保留用户明确的提示与作答偏好。
3. **保证结果拿得回来**。同一条对话保留可分页回读的历史、引用和附件。输出层只隐藏明确标记的内部数据。关键事实带页码，导出有可验证的实际文件。界面可查看处理范围，别让用户主动追问是否读全。
4. **以后换模型时用同一套小样本验收**。先比较直接问模型和经阿蓝处理后的差异。若原模型能完成而阿蓝失败，先定位信息在入口、调度还是交付阶段丢失。把上限按实际模型、权限、时延和成本核定，避免仅把 3 改成另一个页数。

## 哪些限制应保留或另行验证

- **账号和资料边界**。保留归属校验、文档中的指令隔离、用户明确指定的考试规则、批改依据、读写权限、操作确认、防重复和取消恢复。不能为了扩大阅读范围，让模型自行遍历其他用户资料。
- **系统资源**。保留文件大小、解压膨胀、解析超时和并发控制。分段后能续读且知道读到哪里，是合理的保护。24,000 字符的研究证据预算、图片预算和固定页数不能直接相加，含义不同。[研究证据](../../../integrations/deeptutor/research_support.py#L95)有选取和压缩逻辑，需要独立核对长报告，不把它当成普通附件路径。
- **历史和报告**。[报告目录](../../../services/backend/learning/agent_context.py#L5)在最近 50 条带成果的消息里找至多 10 份，有且仅有一个明确候选时可自动载入不超过 96,000 字的全文。更大文档有[每次 16,000 字的分页读取](../../../services/backend/learning/learning_tools.py#L115)。[保存报告到笔记](../../../services/backend/learning/agent_products.py#L84)最多写入 64,000 字，保留完整下载链接。聊天 PDF 可以借鉴这套续读机制。
- **阅读器和语音**。阅读器初始摘录样本 3,000 字，仍有文件编号，[部分 DeepTutor 请求](../../../services/backend/learning/agent_worker.py#L280)能绑定整份。普通附件未用此路径。[英语口述](../../../services/backend/learning/voice_input.py#L14)交给聊天层的是转写结果，[明确限制发音和语速评价](../../../services/backend/learning/agent_worker.py#L205)符合现有证据。命中推导复核时，复核超时或失败可阻断草稿交付，[存在失败提示](../../../services/backend/learning/agent_worker.py#L338)。保留核验，允许重试。
- **记忆和工具**。观察到聊天模型登记的最大输入字段为 1,048,576，工具注册 51、启用 44，其中学习工具 19。还有 9 个学习技能。可用长度和工具会受实际请求、模型、权限和运行时影响。不能据登记值声称每次都能读满或调用所有工具。课程记忆、当前偏好、普通会话上下文、共享召回是不同机制。这次仅确认共享召回开关关闭。不能据此推断没有历史或原生记忆。
- **主动建议、研究与交互图**。[主动学习提醒](../../../services/backend/learning/advice_worker.py#L214)从最多 16 项候选证据中调用模型判断通知、推迟或跳过。它和普通消息下方的建议按钮不同，不能把两者都说成纯关键词规则。[深度研究入口](../../../services/backend/learning/agent_api.py#L190)默认标准深度、显式传网页搜索与抓取工具。实际可用的计算工具还取决于原生运行时，未做完整联网研究。可视化预览只接收 [HTML 和 SVG](../../../services/backend/learning/agent_products.py#L48)，应保留沙箱和网络隔离，补能力可从支持的图表格式和离线资源入手。
- **部署差异**。Web 入口与 5 个静态资源线上取回后与本地构建一致。4 个后端进程的 89 份 Python 源码统一换行后与当前工作区匹配，QwenPaw 插件的 3 份 Python 文件匹配。DeepTutor 部署少了一个旧 PPT 预览模块和对应路由，专用路径返回 404。[预览代码](../../../services/backend/learning/workspace.py#L76)可回退，账号下两份旧 PPT 索引均就绪。不能据此认定旧 PPT 完全不可读。安卓只检查代码、正式包指纹、打包的共用配置，没有真机验证。

## 复现方法

在当前仓库根目录运行。文件名均相对本报告目录，版本为 Web 0.7.0-dev.12、Android 0.7.0（23）、Backend 0.7.0-dev.15。证据文件记录指纹和合成输出。查看结果不需要再请求模型。

1. [probe.py](probe.py) 需要项目后端依赖，在独立 Python 进程中使用内存 SQLite 和临时目录。没有连接真实数据库。图像 OCR、历史、原生传输、课堂模型和部分外部读取使用固定替身，文件解析、附件组装、规则分流、格式校验及输出清理执行实际函数。
2. `--office` 附加使用 python-docx、python-pptx 和 openpyxl 创建有效样本。普通模式的部分后缀测试只检查入口分支。图片预算测试使用有效 PNG 数据加填充，不代表所有相机图片的压缩率。课堂 55 页测试用模拟批处理，只证明 41 页证据没有传入。桥接查询上限单独取部署参数模型验证，没有向用户知识库发送查询。
3. [web_probe.cjs](web_probe.cjs) 使用现有 Web TypeScript 编译器执行建议函数。基础 82 项结果字段在本地与独立的同版线上容器进程逐项一致。本地另有一组 Office 结果。Windows 环境缺少 argon2，验证时只在本地一次性进程对未使用的认证导入使用占位对象，正式容器使用完整依赖。没有改开发环境或认证代码。
4. `--crosscheck` 生成无页码、含两次修订的合成材料并取得原路径提示，以及 XLSX 验证。需和 [native_files.py](native_files.py) 放在一起，依赖 httpx 和 openpyxl。复现脚本默认均不发出模型请求。

```powershell
$dir = "docs/alan-next/基础AI能力审查-v6"
python -B "$dir/probe.py"
python -B "$dir/probe.py" --office
python -B "$dir/probe.py" --crosscheck
python -B "$dir/probe.py" --digest
node "$dir/web_probe.cjs"
```

### 可选的网络对照会产生模型费用

- [compare.py](compare.py) 要求授权的同版 QwenPaw 环境。只接受 `probe.py --prompts` 生成且摘要精确匹配的合成输入，从标准输入读入并显式传 `--run-synthetic`。不同 PDF 渲染器会产生不同图片字节，摘要不同时停止。留存 22 条合成调用，温度为 0，比较时关闭思考，输出上限按组为 128、280、350 个令牌。拟合样本在已经给出完整公式和两个参数后触及测试上限。上述参数只用于对照。未跑原生代理全部工具。
- [native_files.py](native_files.py) 仅在传 `--synthetic-files` 时发出文件请求，要求已有的 DeepSeek 授权环境。脚本在内存创建合成文件，拒绝读用户文件作为输入。文件设一小时过期，测试完成立即删除。留存的 6 份文件共 8 条回答，全部收到删除成功回执，随后查该编号返回不再存在。XLSX 压缩包内的生成时间会使文件摘要随运行变化，单元格内容不变。早期接口和参数预试不计入保留组。测试仅使用已有模型账号。真实文件不会被此脚本发送。
- `brief.pdf` 的两条短材料对照，将 `--crosscheck` 的每个第三列提示作为唯一的用户文本，在同模型、相同温度、思考设置与 360 个输出令牌限制下调用。具体文本和原件回答见 [evidence.json](evidence.json) 的 `files.controls` 和 `files.retained`。没有把生产消息内容、账号、私密文档、服务器连接参数、供应商文件编号或凭据写入复现材料。
- 合成任务主要测材料是否到达与指令是否保留，单轮小样本不用于估计通用模型能力。未逐页比对真实课件图形和公式，未做所有知识库的在线端到端评测，未真实发送提醒、执行写入或测试生产大文件导出。
