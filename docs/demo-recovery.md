# Codex 临时演示源站恢复

在仓库根目录运行 `./deploy/recover-demo.sh`。脚本使用 `learning-domain-stage` 项目、独立的 PostgreSQL 卷和文件卷，等待数据库和 API 就绪，然后从容器内检查网页及认证边界。本机 Web 默认端口为 18180，Backend 为 18110，均绑定回环地址。已有演示使用 `.local/learning-domain-stage/compose.env`，该文件仅所有者可读，Git 忽略整个 `.local/` 目录。

| 场景 | 命令与结果 |
| --- | --- |
| 暂停后恢复，或容器丢失但卷保留 | `./deploy/recover-demo.sh start` 使用原卷恢复服务。重复运行可复用已启动的服务。 |
| 首次建立空演示 | `./deploy/recover-demo.sh init` 生成随机数据库凭据。发现同名卷或已有配置时停止。 |
| 备份 | `./deploy/recover-demo.sh backup .local/backups/demo-01`。使用新的目录名。脚本短暂停止 Backend，使数据库和文件保持一致，并在退出时重新启动 Backend。 |
| 在全新环境恢复 | 安全取回备份目录，运行 `./deploy/recover-demo.sh restore /path/to/backup`。校验通过后，恢复到新卷，生成新的数据库连接密码。原有用户、有效会话和文件元数据随数据库恢复。 |
| 启动已授权隧道 | 在部署进程中安全绑定该项目专用的 `LEARNING_TUNNEL_TOKEN`，然后运行 `./deploy/recover-demo.sh tunnel`。脚本记录应恢复隧道，并检查连接器的 `/ready`。管理用的 `CLOUDFLARE_API_TOKEN` 只用于 Cloudflare API。 |

备份包含上传文件、账号密码摘要、会话摘要和服务绑定，应保存在受控位置。需要抵御整台云机器丢失时，须把备份导出到独立位置。本机副本只能覆盖本机数据仍可读取的情形。请只恢复自己保存的可信备份。新机器还需要 Docker Compose 以及构建依赖的网络访问，企业 CA 环境可设置 `BUILD_CA_FILE` 指向可信证书包。

隧道和 DNS 的权威配置位于 Cloudflare 账户。备份只记录是否启用了连接器，不包含管理或连接凭据。保留原连接器容器时可以直接重启；在新机器上重新创建连接器需要重新绑定专属凭据。恢复脚本只管理核心演示服务及其可选隧道。连接器就绪后，还需从公网运行 `deploy/verify_web.py` 校验登录和文件回读。

## Tunnel 网络前提

默认区域通过 `_v2-origintunneld._tcp.argotunnel.com` 查询 SRV，解析 `region1.v2.argotunnel.com` 与 `region2.v2.argotunnel.com` 的 A/AAAA。QUIC 使用出站 UDP/7844，HTTP/2 使用出站 TCP/7844。采用 SNI 过滤的出口还须核对官方的 SNI 清单。管理 API 的 HTTPS 放行与这两个传输协议的出口授权需要分别检查。配置有效的连接凭据及许可后，连接器可通过 `--protocol quic` 或 `--protocol http2` 单独验证每种传输，以边缘注册成功及 `/ready` 为准。[Cloudflare 官方防火墙说明](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/configure-tunnels/tunnel-with-firewall/)

## 2026-11-30 验证记录

- 重新连接当前 Codex 环境后，按旧文件名找到了上一轮演示的数据库记录，并从原文件卷读取内容，SHA-256 与上传当时一致。
- 停止三个演示容器后运行恢复脚本，再强制重建三个容器并保留卷。两次都使用原会话读到了同一所有者、文件 ID 和文件字节。
- 将备份恢复到一个不同 Compose 项目及两个空白卷中，使用原会话读回 32 KiB 文件，SHA-256 为 `4fe7ca594f35d33535c4791645c625e57e44da6510931ccc5eb9907ee117091e`。此项模拟数据卷丢失后的恢复；整台 Codex 实例替换时的快照保留策略仍未实测。
- 本地 Chromium 完成登录、上传、下载比对、刷新和退出。托管环境的运行实例未绑定管理令牌或连接凭据；在应用网络中查询官方 SRV 和两组边缘名称 A/AAAA 均无可用答案。固定 `--protocol quic` 和 `--protocol http2` 分别运行连接器时，两者均停在凭据查找阶段。没有得到传输握手、边缘注册或公网验收结果。
