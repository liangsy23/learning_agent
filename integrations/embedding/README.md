# 本地 Embedding 服务

阿蓝的可选 CPU 语义向量服务，兼容 OpenAI `/v1/embeddings`。这是实际的 BGE 模型推理；不提供示例向量，也不要求购买 API。模型和密钥独立保管，不提交 Git。

服务器Ark适配容器已实际构建和调用，Compose与两个原生系统的不同URL填写方式见[候选服务器配置](../../docs/integration-release-candidate.md#服务器配置)。追加`deploy/embedding.compose.yaml`后不依赖Windows主机19096端口；密钥仍由自己的服务器文件提供，没有打进镜像。

## 火山方舟 API 方案

`ark_server.py` 将火山方舟 `/api/v3/embeddings/multimodal` 的文本输入转换为 OpenAI 风格批次。当前实测模型 `doubao-embedding-vision-251215`、2048 维。每段文本单独发送到方舟，最多并发 4 个请求，再按原顺序返回；不能直接把多个文档片段放进同一多模态输入，因为那会得到融合向量。本适配器当前只开放文本，不能据此声称图片或视频检索已接入。

采用已有 Python >=3.10 环境和 `ark-requirements.txt` 的依赖。设置 `ARK_EMBEDDING_KEY_FILE` 为自己的方舟密钥文本路径、`ALAN_EMBEDDING_KEY_FILE` 为适配器的独立访问密钥路径，运行 `python -m uvicorn ark_server:app --host 127.0.0.1 --port 19096 --no-access-log`。密钥只由服务端读取，不填到客户端，不提交仓库。`ARK_EMBEDDING_MODEL` 默认使用上述模型。

DeepTutor 增加独立 Embedding profile，Endpoint 填实际可达的 `/v1/embeddings`，模型填上述名称、维度 2048，凭据填适配器访问密钥。Docker 访问本机用 `host.docker.internal`；服务器部署时运行自己的适配器，不能照填本机地址。可用 `ark.Dockerfile` 构建服务，两个密钥文件只读挂载后通过上述环境变量指定；镜像构建不包含密钥。

新 profile 保留旧 BGE 模型绑定；使用新 API 的资料必须重新索引，不能混用 512 维旧索引。`/health/ready` 只表示配置就绪，真实可用性必须通过实际 embedding 请求和资料检索验收。接口、维度与多模态含义参见[方舟官方向量化文档](https://docs.volcengine.com/docs/ark/vectorization)。

## 当前验收配置

- BAAI/bge-small-zh-v1.5，revision `7999e1d3359715c523056ef9478215996d62a620`，512 维、CLS pooling、L2 归一化。
- 模型来源：[官方模型页](https://huggingface.co/BAAI/bge-small-zh-v1.5)。将官方 tokenizer、config 和 model.safetensors 文件下载到自己的模型目录；服务仅从这个目录加载，不执行远端模型代码。
- 每批最多 32 段，每段最多 512 个 tokenizer token；超长请求返回 400，不静默截断。DeepTutor 当前验收采用 chunk 256 / overlap 32 / vector top-k 5。该小模型用于中文资料验收，不能据单一材料宣称其他语言和长资料效果等同商用模型。

## 启动

先选用已登记的 Python >=3.10 和 CPU PyTorch，再在项目隔离环境安装 requirements.txt；基础环境不要覆盖。配置以下环境变量后运行 `python -m uvicorn server:app --host 127.0.0.1 --port 19095`（工作目录为本目录）：

| 环境变量 | 含义 |
| --- | --- |
| ALAN_EMBEDDING_MODEL_DIR | 已下载的模型目录绝对路径 |
| ALAN_EMBEDDING_KEY_FILE | 保存自己随机访问密钥的本机文本文件路径 |
| ALAN_EMBEDDING_THREADS | CPU 线程数，默认 2 |

`/health/ready` 表示模型已实际加载；`/v1/embeddings` 必须携带 Bearer 密钥，model 填 `BAAI/bge-small-zh-v1.5`。本轮本机隔离环境入口与工具版本见统一 DEV_ENVIRONMENTS.md，不在这里复制第二份环境清单。

## DeepTutor / 阿蓝连接

DeepTutor Embedding profile 填实际可达的 `/v1/embeddings` 地址、模型名、512 维和自己的密钥。Docker 访问 Windows 本机服务时地址使用 `host.docker.internal`；应按自己的网络边界设置服务监听/防火墙。阿蓝后台与 DeepTutor 必须配置同一个私有 `DEEPTUTOR_BRIDGE_KEY`，供原生检索桥读取实际片段，客户端不能看到该密钥。

生产部署需要在服务器运行自己的模型服务或改填可用 Embedding API。电脑本机回环地址不能直接填给远端服务器；本轮没有把这项服务部署到线上。更换模型或向量维度后必须重建知识库，不能混用旧索引。当前资料集合支持新增、状态、选择和源删除后拒绝检索；原生数据物理删除、模型变更后的一键重建还未完成。

## QwenPaw ReMe 与跨会话接续（Backend 0.7.0-dev.4）

ReMe 的记忆向量配置与 DeepTutor 的知识库配置独立。在每个账号专用的 QwenPaw 工作区配置实际 Embedding 提供方，先通过原生连接测试，再重建记忆向量索引。使用方舟适配服务时选 OpenAI 兼容接口、模型 `doubao-embedding-vision-251215`、2048 维；QwenPaw 的 base URL 填可达的 `/v1`，不要再附加 `/embeddings`。本轮两个隔离实例都实际测试出2048维，并完成原生 embedding reindex；检索回执实际同时有 vector / keyword 命中。

准备好账号绑定和记忆服务后，可在自己的部署 `.env` 设 `LEARNING_SHARED_MEMORY=true` 并重建 backend / agent-worker。默认关闭。后端按账号将已完成的可见对话镜像为原生索引文件，回读核对后保存0014派生回执；原会话仍是原始记录，不由模型摘要替代。一个原生实例只能绑定一个账号。

当前跨会话入口是自然提问，例如“接着上次的实验”，没有新增手机管理面板。同一会话优先使用自身历史；跨会话检索按原生相关性、用户明确编号/引号名称、实际来源关系和邻近消息恢复讨论，并再次核对账号与归档状态。它不是完整历史倾倒，也不宣称所有同义问法、原生记忆编辑/删除及全部自动提炼生命周期已统一。找不到对应记录时不应用相似实验代替。

实现复用原生工作区记忆文件接口和 `/reme search`，不注册私有插件HTTP路由。固定原生版本对命令输出限长；结构化结果截断时只取原生定位，再回读阿蓝原始消息，不使用截断摘要作为事实。已有原生索引副本若与待同步内容不同则保留；人工档案的显式清空继续优先于旧记录。
