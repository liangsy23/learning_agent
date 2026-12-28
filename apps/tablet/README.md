# 阿蓝作业本 1.1.0 · 手写提交版

这是横屏优先的 Android 作业本，包名为 `dev.learning.alan.homework`，版本号为 `1.1.0`，内部版本为 `9`。要求 Android 8.0 或更高版本和较新的系统 WebView。书写、导入、阅读历史与导出都可以离线使用。

## 学习空间

- **阿蓝** 按时间显示各门课的问答、批改和复查。可以搜索旧问题，从回复下方的来源回到作业页。主对话在本机检索近期和相关记录。点加号可以手动引用问答、错题和文字笔记，点「查看关联」可以逐条移除或仅发送本次问题。一次最多附带三段文字，每段最多 500 字符。全量历史和图片不会自动发送。
- **我的课程** 可以添加和编辑课程，导入教材，把已有的作业归类，或者使用选定的资料开始一份作业。
- **我的作业** 可以按状态筛选、更改课程、标记完成或打开原稿。带有红圈的步骤按笔迹版本核对复查结果，后续笔迹变动会使先前结论失效。
- **学习成长** 根据提问、作业笔迹、错处、订正、复查和完成记录生成时间线。按课程和时间筛选后，可以查看原作业或回到当时的对话。旧版没有逐轮时间戳的记录沿用原会话时间。

数据在一个应用安装内共享。IndexedDB `alan-exercise` 升级到版本 2 时只补建缺少的表，保留原有作业、页面、问答和偏好。材料副本在应用私有目录。没有网页账号同步或自动云备份。请在清除应用数据、卸载或更换设备之前导出作业。

## B 版书写工作台

左侧打开 PDF、图片、PPTX 或旧版 PPT，右侧在独立答题纸书写。旧版 PPT 仅预览分页文字，复杂课件可转 PDF。拖动中间分隔条改变宽度，双指移动与缩放。窄屏自动上下排列。笔盒左端可拖动，双击手柄复位。钢笔和铅笔写正文，红笔和荧光笔写批注。新页默认点阵，旧页保留原底纹。

「圈选提问」可以选取任一侧的内容。点「批改」检查整页或圈选作答。批改前应用按笔迹分段，在临时截图上标注编号。结果按笔画 ID 绑定，在独立图层绘制红圈。点圈查看错因与解法，拖动讲解窗时仍可以在窗外书写。点「看看我改得对不对」预览原位置的新笔迹。密集连写、跨行或在其他位置重写时，先核对预览，必要时重新圈选。复查只针对当前一步。

导出使用 Android 系统文件选择器。PDF 按 A4 比例写入右侧笔迹，默认白纸且只含正文。可选择页码、底纹和批注。导出的红圈是静态标记，左侧题目、工具栏和聊天记录不会进入文件。

## Windows 上构建

在仓库根目录使用 PowerShell 7 和 Windows x64。首次构建下载并按脚本中固定的哈希校验 JDK、Android API 35 平台库、AAPT2、D8 和 apksig。复用工具时可以省略 `-FetchTools`。

```powershell
& .\apps\tablet\build.ps1 -WorkRoot "$PWD\.local\tablet-build" -FetchTools
```

输出为指定工作目录下的 `alan-tablet.apk`。也可以用 `-OutputApk` 指定目标。未指定工作目录时默认使用相对于仓库根目录的 `../../work`。构建会检查 APK v2/v3 签名、嵌套资源路径和资源对齐。

签名材料首次在 `.local/tablet-signing` 生成，已排除在 Git 之外。原设备覆盖升级需要同一签名。新克隆生成的密钥不同，请使用独立测试设备，避免丢失原有作业。此提交配套的本机签名 APK 的 SHA-256 为 `a168c6e7eaf72fd3fdef1409ffcfb41cc5d439b8c4b71dc4b6b37ffb82bcc56f`。

## 可选的 Windows 连接

在线问答、批改和复查由 `desktop/vault_bridge.py` 连接 Windows 凭据管理器。安卓应用不申请网络权限，不保存 API 密钥。主对话与讲解追问只提交预览中的文字，圈选和批改最多附带两张截图，单步复查为一张局部截图。用户在 Android 确认后才通过电脑发送到 OpenAI 官方接口。模型为 `gpt-6-luna`，低推理强度，输出含推理至多 1200 token。请求失败不会自动重发。实际计费以服务商用量为准。

桥接程序按安装包 SHA-256 核对设备。重新构建后，先验签并确认产物来源，再将本地 `vault_bridge.py` 的 `PIN` 配置为该 APK 的 SHA-256。请不要移除校验。私有签名、已安装 APK、运行时凭据、Android SDK 和模拟器镜像均不在仓库里。

在 Windows 上使用 Python 3.14 和官方 Android Platform Tools。电脑连接程序默认从相对于仓库的 `../../work/emu/sdk/platform-tools/adb.exe` 启动专用 ADB，端口为 5049。模拟器入口核对 `emulator-5586` 和 AVD 名 `AlanHomework35`。实体平板模式要求仅有一台已授权 USB 调试的设备。先打开已安装的应用，然后在仓库根目录按需运行。

```powershell
# 连接已运行的模拟器，首次可加 --setup 打开本机凭据输入窗口
py -3.14 -I -B -S apps/tablet/desktop/vault_bridge.py
# 连接 USB 平板，首次可加 --setup
py -3.14 -I -B -S apps/tablet/desktop/vault_bridge.py --usb
```

凭据名为 `AlanHomework:OpenAI:api.openai.com`。仅在受信任的 Windows 用户和设备上使用。可以从 Windows 凭据管理器移除该通用凭据。请勿在命令行、聊天记录、配置、日志或 APK 内写入密钥。结束后关闭连接程序和 USB 调试。

## 离线回归测试

在仓库根目录执行。浏览器测试使用 `apps/web` 的 Playwright 和本机 Edge，也可以通过 `ALAN_BROWSER_PATH` 指定 Chromium 可执行文件。原生选择器和模型请求使用测试替身，无需 API Key。

```powershell
npm ci --prefix apps/web
node apps/tablet/tests/offline.cjs
py -3.14 -I -B -S -m unittest discover -s apps/tablet/tests -p "test_vault*.py"
```

自动测试覆盖旧库升级、跨科目检索和引用、移除关联、草稿、笔迹持久化、工具、作业状态、成长记录、设备身份与请求边界。1.1.0 在 Android 15 平板模拟器中覆盖安装并打开了旧作业、PPTX 和 PDF，验证了课程关联、成长回跳、红圈讲解、拖动笔盒和窗口、手写撤销以及三页 A4 PDF 导出。本轮未在实体平板测试，未重放付费请求。

图标、课件解析与数学排版相关许可见 `src/main/assets/icons-license.txt`、`src/main/assets/slides-LICENSE.txt` 和 `src/main/assets/math/LICENSE`。
