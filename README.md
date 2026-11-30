# Learning Agent Windows 本地测试包

[下载 Windows x64 测试包](https://github.com/liangsy23/learning_agent/raw/refs/heads/windows-test-package/LearningAgent-Windows-x64.zip)

解压后先看「开始前请读.txt」。本包针对 Windows x64、Python 3.12 x64 和 PostgreSQL 16，内含预构建网页、安卓调试 APK 和离线 Python 依赖。运行 `start.cmd` 后，电脑浏览器可在 `http://127.0.0.1:8010` 登录和排课。要连接安卓真机，可按包内说明准备 Android Platform-Tools 并运行 `connect-phone.cmd`。

项目源码版本为 [9d29fd3](https://github.com/liangsy23/learning_agent/commit/9d29fd36d552995366ef6fd7f8321c12db679083)。网页与后台流程已在 Linux 上验证，Windows 启动脚本仍待实机验证。

SHA-256 为 `a4cf2d33f7908ffdce9f94fbef7bbe7ad48e28d292360ae6170e1328c35d2be2`。
