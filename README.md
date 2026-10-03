# Bilibili Drops Miner

这是 [mi0e/BiliBiliDropsMiner](https://github.com/mi0e/BiliBiliDropsMiner) 的桌面增强 fork。它保留多房间、多会话、任务进度和通知能力，并补充了 Cookie 持久化、当前 Chrome 账号同步，以及从直播间自动解析任务 ID 的完整流程。

- [下载最新 Release](https://github.com/MarchPhantasia/BiliBiliDropsMiner/releases/latest)
- [上游项目](https://github.com/mi0e/BiliBiliDropsMiner)

## 本 fork 的改动

- GUI 自动保存最后一次输入或同步成功的 Cookie，重启后自动恢复。
- 提供 Chrome 配套扩展，从当前 Chrome Profile 读取已登录的 Bilibili Cookie，无需在临时浏览器中重复登录。
- 点击任务 ID 右侧“自动获取”直接从直播间 HTML 解析，无需浏览器或 WebDriver；“浏览器获取”及房间号 Enter 快捷键保留浏览器后备流程。
- 自动点击页面中可见的 DAY 任务标签，并监听真实的 `/x/task/totalv2` 请求。
- 检测到多个日期任务组时弹出选择框；同一日期存在多个任务时自动用逗号合并。
- 保留临时 Chrome / Edge 自动登录流程作为 Cookie 获取的后备方案。

## 快速开始

1. 从 [Releases](https://github.com/MarchPhantasia/BiliBiliDropsMiner/releases/latest) 下载对应平台的发行包。
2. Windows 解压后运行 `Bilibili Drops Miner.exe`；macOS 将应用拖入 `Applications`。
3. 用“扫码登录”或 Chrome 插件填入 Cookie，填写直播间号，点击任务 ID 的“自动获取”；账号校验通过后点击“启动”。

## 上游 1.7.0 整合

本次整合来源是 `mi0e/BiliBiliDropsMiner` 的 `v1.7.0`（`a0d8bd51728aabaef66c651613324adba15d9ce8`），不是本 fork 自己的同名标签。包含：

- `8afa937`：新版活动页 `__BILIACT_EVAPAGEDATA__.layerTree` 解析与静态/浏览器双模式任务发现。
- 扫码登录、账号校验与 Cookie 失效/账号变化自动停机。
- 可选自动领奖、配置持久化及停止/心跳阻塞修复。
- GitHub Actions 正式版/预览版发布选项；发布地址仍指向本 fork，不会发布到上游。

在上游解析器之上补充了无 DAY 标签的任务列表支持。保留本地现代化界面、Cookie 持久化、Chrome 配套扩展、Native Messaging、Windows Driver 版本检查和单任务低内存构建。未混入上游 1.7.0 之后的 Docker WebUI/仪表盘功能。

发布包目前使用 ad-hoc 签名，未做 Apple notarization。只应从本仓库 Release 下载，并先核对 Release 中提供的 SHA-256。

## 使用当前 Chrome 账号

应用内置一个 Manifest V3 配套扩展。Windows 和 macOS 都必须先在要使用的 Chrome Profile 中手动加载一次：

1. 点击界面中的“安装 Chrome 插件”。应用会把插件资源更新到固定的用户目录、注册并验证本机通信组件，然后打开 `chrome://extensions/`；不会打开文件管理器或修改 Chrome Profile 文件。
2. 如果装过 1.0.0 版本，先在扩展管理页删除它。开启“开发者模式”，点击“加载已解压的扩展程序”。
3. 安装按钮已将固定插件目录复制到剪贴板，在目录选择框中直接粘贴：

   ```text
   Windows: %LOCALAPPDATA%\BiliBiliDropsMiner\ChromeExtension
   macOS: ~/Library/Application Support/BiliBiliDropsMiner/ChromeExtension
   ```

4. 确认扩展版本为 2.0.0、处于启用状态，并且当前 Chrome Profile 已登录 Bilibili。回到应用点击“从浏览器获取 Cookie”。

应用会打开普通的 Bilibili 首页；扩展内容脚本识别一次性请求 ID 后，从当前 Profile 读取 Cookie，并通过 Native Messaging 回传。应用可以区分以下结果：本机通信组件注册失败、插件未响应、插件已连接但当前 Profile 未登录、同步成功。

Windows 版每次启动及每次同步前都会把用户级 Native Messaging 清单重写为当前正在运行的 EXE，同时写入 Chrome 会查询的注册表视图，并立刻读回验证。验证失败时不会再误报“插件未安装”，也不会打开浏览器。

普通 Windows 程序不能静默安装自托管的解压扩展，这是 Chrome 的分发限制；因此不存在可靠的“一键自动安装”实现。安装一次后，扩展会保留在该 Profile 中。

扩展安装后的固定 ID 为 `illpcmbmojgliojnfhleklbdonlhmhfc`。也可以点击 Chrome 工具栏中的扩展图标手动同步。

扩展只申请：

- `cookies`：读取 `.bilibili.com` 下白名单中的登录 Cookie。
- `nativeMessaging`：把 Cookie 发送给本机的 Bilibili Drops Miner。
- `https://*.bilibili.com/*`：限制站点访问范围。

本机接收端只接受这个固定扩展 ID，并只保存 `SESSDATA`、`bili_jct`、`DedeUserID` 等必要字段。Windows 会在当前用户的 Chrome Native Messaging 注册表项中登记接收端，macOS 使用用户级 Native Messaging manifest。Cookie 通过 Qt `QSettings` 保存在当前用户配置中，属于本机明文持久化，不是系统密钥链加密存储。不要共享配置文件、Cookie 或包含 Cookie 的截图。

## 自动获取任务 ID

在“房间号”中输入直播间 URL 末尾的数字，例如 `23612045`，点击“自动获取”。程序会通过 HTTP 读取静态页面，优先解析新版 `layerTree`，兼容旧版 `__initialState`。这一步不使用 Cookie、不启动浏览器，也不依赖插件或 WebDriver。

若静态页面没有任务数据，可点击“浏览器获取”（或在房间号中按 Enter）。程序会用一个独立的 Chrome / Edge 会话打开：

```text
https://live.bilibili.com/23612045
```

浏览器模式先解析页面 HTML，再尝试点击 DAY 标签读取 `totalv2` 请求和运行时状态。即使临时扩展未回传 HTML，也可通过 WebDriver 读取页面源码。

- 多个 DAY：弹出任务组选择框。
- 同一 DAY 多个任务：写入逗号分隔的多个 ID。
- 无 DAY 标签：解析独立任务列表；只有一组时直接回填。
- 未检测到任务：确认该直播间当前存在掉宝活动后重试。

`totalv2` 是已知任务 ID 的进度查询接口；任务 ID 本身来自直播活动页面的数据和标签交互，而不是通过房间号直接查询 `totalv2` 得到。

## 其他功能

- 多房间并发挂机，每个房间可配置多个会话。
- 任务进度自动轮询和手动刷新。
- 本地二维码生成和扫码登录；账号状态显示、Cookie 失效或切换账号时自动停机。
- “自动领取”默认关闭；勾选后在刷新检测到任务完成时领取奖励，并保存该开关到配置。
- Gotify、Server 酱通知。
- GUI 配置导入/导出、运行日志和任务完成提醒。
- CLI 模式，适合服务器或纯命令行环境。

## 源码运行

需要 Python 3.10 或更高版本：

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python bilibili_gui.py
```

CLI 示例：

```bash
python bilibili.py \
  --cookie "SESSDATA=xxx; bili_jct=xxx" \
  --rooms "23612045" \
  --task-ids "taskId1,taskId2"
```

查看全部参数：

```bash
python bilibili.py --help
```

## 构建 Windows 程序

在 Windows 目标环境安装依赖后执行：

```powershell
python build_nuitka.py --target gui --clean
```

唯一发行目录为 `dist-nuitka/Bilibili Drops Miner/`，需保留其中的全部依赖文件，不能只复制 EXE。构建固定使用 `--jobs=1 --low-memory --lto=no`。Nuitka 成功后自动删除中间 `.build`；可另行清理仓库的 `.nuitka-cache` 和源码 `__pycache__`，不要删除发行目录中的依赖。

## 构建 macOS 应用

在目标架构的 Mac 上安装依赖后执行：

```bash
python build.py --target gui --clean --dmg
```

产物位于：

```text
dist/Bilibili Drops Miner.app
dist/Bilibili Drops Miner-macOS.dmg
```

PyInstaller 会将 Selenium、Chrome 配套扩展和 Native Messaging 接收端一起打入 `.app`。在 Apple Silicon Mac 上构建的是 arm64 产物；Intel 版本需要在 x86_64 Python 环境构建。

## 测试

```bash
python -m unittest discover -s tests -v
```

测试覆盖 Cookie 持久化、Chrome 配套扩展、Native Messaging、直播页任务分组解析、GUI 状态和既有任务逻辑。

## 常见问题

### 为什么提示没有检测到插件？

程序不会读取 Chrome 的 `Preferences` 或 `Secure Preferences` 文件来猜测插件状态，因为这些文件不是公开检测接口，也不能可靠代表实际响应能力。程序先验证 Native Messaging 注册，再打开普通 Bilibili 页面发起一次带请求 ID 的真实同步。只有当前 Profile 中的 2.0.0 扩展实际回传结果，才判定插件已连接。

如果曾安装从发行目录加载的 1.0.0 版本，请点击“安装 Chrome 插件”，删除旧扩展，并从程序给出的固定 AppData 目录重新加载 2.0.0。以后清理或重建 `dist-nuitka` 不会再破坏这个固定插件目录。

### 为什么 Cookie 自动获取仍然打开了新浏览器？

“从浏览器获取 Cookie”只使用当前 Google Chrome Profile，不会静默切换到临时浏览器。旧的“自动获取”兼容入口在不支持扩展集成的环境中仍保留临时 Chrome / Edge 流程。

### 为什么任务时长一直为 0？

平台任务进度不是实时结算的，启动后通常要等待至少 30 秒。若预估观看时长增长但接口进度长期不变，可能是账号风控或活动状态变化，应先停止工具并在官方直播页验证。

### 线程数是否越高越好？

不是。过高的并发或频繁启停会增加请求失败和账号风控风险。请从较小值开始，根据网络与任务进度逐步调整。

## 免责声明

本项目主要用于个人学习和研究，不保证稳定性或任务结果。软件授权范围以 MIT License 为准；使用本项目请遵守第三方权利与平台规则。

## License 与致谢

本 fork 基于 [mi0e/BiliBiliDropsMiner](https://github.com/mi0e/BiliBiliDropsMiner)，保留上游作者归属和随 1.7.0 引入的 [MIT LICENSE](LICENSE)。
