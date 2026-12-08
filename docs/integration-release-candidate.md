# 阿蓝原生能力整合候选

候选构建 1 · GPT · 2026-12-08。分支 `feat/upstream-parity`，main 起点 `6e45f8a`。本文件描述可复查的候选成果，不能作为已合并或已上线的公告。开放式研究仍有内容失败，正式发布条件尚未满足。

## 版本与交付

| 组件 | 候选版本 |
| --- | --- |
| Backend / agent-worker | 0.7.0-dev.7 |
| Web | 0.7.0-dev.3 |
| Android | 0.6.0-dev.4，versionCode 13，`dev.learning.agent.lan` |
| 阿蓝 QwenPaw 学习插件 | 0.7.0-dev.4 |
| DeepTutor 上游 | `122cd9846e692fe8e5637815a626e906d4f7dc9c`，1.7.4 |
| QwenPaw 上游 | `0853f0cad2ad76e7b96bb87ec9afe4e2a77e727b`，2.3.1b2 |

完整 backend、Web、QwenPaw、DeepTutor、官方执行 runner 和 Ark Embedding 镜像均已实际构建。QA 使用构建镜像，移除了应用源码挂载；不是只把开发目录挂进旧容器。上游源码固定不代表 Python 间接依赖全部固定：本次新 DeepTutor 镜像解析到 OpenAI 3.66.0，旧 QA 是 2.54，已在新镜像做真实调用验收。随候选产物保留镜像 ID 与运行库版本清单，本地镜像标签不表示已上传镜像仓库。

本机交付目录为忽略目录 `.local/upstream-parity/candidate-artifacts/`：正式包名 APK、源码快照、构建清单、校验值和本说明副本。源码快照不含 `.env`、模型密钥、个人数据、运行卷、依赖缓存或私有执行原文。完整原始回执和截图留在 `.local/upstream-parity/`；团队共享的结论见[验收评审](../acceptance/upstream-parity/review-integration-2026-12-07.md)。

## 实际验证

下面按各自场景记录，不能相加成一个“通过率”。语义判断来自阅读实际完整答案，界面判断来自实际截图。

| 范围 | 本次新构建中的结果 |
| --- | --- |
| 后端隔离回归 | 90 passed / 1 skipped / 2 warnings；独立 schema 和临时文件，未跑在生产数据上 |
| 知识库 | 新资料实际建库、随机标签、更正、缺失事实、跨引擎、账号隔离和删源拒绝，12项；改连容器 Embedding 后另一次12项通过 |
| 阅读与笔记 | 独立原版对照；指定真实 PDF 第2页、先不保存、确认仅改两行、另一引擎读回，13项通过 |
| 学习与批改 | 原生题卡、实际错误作答/批改、跨会话题目隔离，6项通过；100 nF / 0.1 µF / 470 µs 的答案已读 |
| 新会话接续 | 独立原版 ReMe 对照；更正后新会话接续及原讨论归属21项通过，正确保留当时3.4 V与当前3.2 V；Web/APK结果及公式截图已查看 |
| 任务管理 | Web实际创建和改期→APK暂停→服务端确认→到期前删除，最终手机截图已查看；系统通知/循环调度/时区边界未计入 |
| 可视化 | 新原生HTML的实际保存/鉴权5项；Web滑块将1.00 ms变为10.0 µs、τ处63.2%读数与重置，桌面/窄屏/APK截图已查看；未据此声明全部renderer支持 |
| 执行 runner | 完整官方镜像；真实原生Python+NumPy计算、同工作区文件和C编译3项通过；保留原生授权与内存/时间限制 |
| APK覆盖升级 | 模拟器上的真实正式旧包0.5.4/code9，经`install -r`升级至code13；同包名/同证书、旧登录态解密、账号/地址/token不变10项通过，随后恢复原包和原数据 |

旧批次另有真实文件/Skills/MCP、前台子任务、取消恢复等证据，见[能力矩阵](upstream-capability-matrix.md)，没有因当前子场景通过而改写此前失败记录。嵌套/后台/批量Agent的成果与取消、所有记忆生命周期、更多题型/文件格式等仍不在已通过范围。

APK SHA-256：`301db44097387c0645f265b9db7fd0b8c06acc0a78a5f49db5a93d0ec1e353f4`。

签名证书 SHA-256：`028ee516259727831d78c1bcb314a6531e660761b070202e3eb94215eb119e1d`。同包名还必须同签名才能覆盖；队友自己电脑的默认调试签名不能保证相同。当前包可以修改登录页服务地址，首次默认地址仍为维护者域名，安装不等于服务器已升级。USB仅用于开发调试，日常访问可达的HTTPS服务器无需USB或本机Docker。

## 服务器配置

沿用[队友部署指南](team-handoff.md)创建自己的账号、数据库及每个账号专用上游实例。不能把维护者域名或本机QA端口当作队友可修改的后端。升级既有服务器时先备份数据库、文件和原生运行卷，保留现有 Compose 项目名；本候选尚未在生产执行升级。

DeepTutor资料检索与QwenPaw记忆的Embedding配置相互独立。服务器可使用本仓库的可选适配容器，不能依赖Windows电脑上的`host.docker.internal:19096`：

1. 按README固定两个上游检出版本并设置`UPSTREAM_DIR`、`DEPLOY_DIR`、`LEARNING_SUBJECT`、`TOOL_TICKET`。`DEEPTUTOR_BRIDGE_KEY`在backend、worker和专用DT中相同；不是用户登录token。
2. 在服务器准备两个独立私密文本文件：Ark上游API密钥，以及自己生成的适配器访问密钥。`.env`中的`ARK_EMBEDDING_KEY_FILE`和`ALAN_EMBEDDING_KEY_FILE`填服务器实际绝对路径，不写密钥内容。
3. Compose追加`-f deploy/embedding.compose.yaml`。该服务不公开端口，密钥作为文件secret挂载，根文件系统只读。`/health/ready`只表示配置存在，仍需真实向量请求验收。
4. DT的Embedding endpoint填`http://embedding:8000/v1/embeddings`，QP ReMe的base URL填`http://embedding:8000/v1`；模型填`doubao-embedding-vision-251215`，2048维。两处凭据均为适配器访问密钥，不能把Ark密钥当作适配器凭据。独立原生工作区需各自配置和测试。
5. 同模型/同维度只换网络地址可保留既有索引；更换模型或维度必须重新索引，不混用512维BGE旧索引。记忆服务准备并实际reindex后，才按需开启`LEARNING_SHARED_MEMORY=true`。

启用原生执行还需追加`-f deploy/deeptutor-exec.compose.yaml`。先由DT创建`dt-home`里的`data/user/workspaces`，使volume subpath确实存在并由运行UID可写，然后启动runner。它只挂载工作区子路径，使用内网、只读系统、时间/内存/进程配额；真实NumPy调用通过实际请求env补单线程默认值，避免512MiB原生地址空间限制被OpenBLAS线程映射耗尽。没有放宽原生资源限制。

## 仍未通过与发布条件

研究的执行与正确性分别判定：真实检索、原文读取、计算、报告阅读、修订落盘和哈希可以成功，报告仍可能错误地把纯电阻变化或集中并联电容说成必然增加动态阶次，或把有限区间末值当作渐近值。原版也有错误，阿蓝还出现额外错误，不能归咎于单一共同模型就判等价。

已修复原文工具缺失、工具失败状态、等待输入和两层证据截断。进一步发现固定上游写作强制`reasoning_effort=none`；曾限定DeepSeek报告写作试验low与24000总输出预算，实际新报告`3642d3cd`和后续操作卡仍语义失败，因此撤回该默认调整，没有把未证实有效的额外耗时放进交付源码。该次还实际遇到本机DNS返回198.18网段、原生SSRF检查拒绝抓取公开域名的问题，保留原始拒绝，不关闭安全检查或声称原文已读取。

标准深度48db7d2a的独立原版/阿蓝对照已完成，实际研究/报告/操作卡9项执行通过，但报告有误差方向和加载概念错误，继续保留语义失败；临时公开DNS映射已从两个隔离容器恢复。完整候选验收通过后，才可合并/部署并对外发布配套APK。不能将本说明中的候选构建当作公开服务器已更新。
