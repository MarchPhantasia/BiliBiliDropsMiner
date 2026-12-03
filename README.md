# Bilibili Drops Miner

这是 [mi0e/BiliBiliDropsMiner](https://github.com/mi0e/BiliBiliDropsMiner) 的桌面增强 fork。除了当前 Chrome 账号同步和任务发现，它着重回答一个使用中的问题：**程序在运行，平台真的在记进度吗？** 内置“进度哨兵”，根据实际任务响应观察增长、估算达标时间，并提供可安全分享的脱敏诊断报告。

- [下载最新 Release](https://github.com/MarchPhantasia/BiliBiliDropsMiner/releases/latest)
- [上游项目](https://github.com/mi0e/BiliBiliDropsMiner)

## 本 fork 的改动

- 进度哨兵：当前观察段增长、基于实测斜率的达标时间、停滞/数据不可用区分，以及白名单脱敏报告。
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

在上游解析器之上补充了无 DAY 标签的任务列表支持。保留本地现代化界面、Cookie 持久化、Chrome 配套扩展、Native Messaging、Windows Driver 版本检查和单任务低内存构建。

## 上游提交跟进（2026-10-17）

本轮从上述 `a0d8bd5` 基线跟进到 `mi0e/BiliBiliDropsMiner` 的 `0200d60f151ed2ccc1f884f039d2bf7c52a42f78`（上游提交日期 2026-10-03），不是新的版本标签：

- `d52d1bc`：独立 Docker/WebUI 入口，扫码/手动登录、任务发现、领取与运行控制。
- `c4e3aa2`：直播间标题、实际运行会话数，以及后台任务进度回调。WebUI 读取后台结果，不需要每次刷新页面都查询 B 站任务接口。
- `486fce1`：WebUI 运行中重新发现/选择任务及更新手动任务 ID；领奖结果独立浮层，不覆盖进度。
- `2c102ef`：扁平活动页解析修复。此 fork 已有等效支持，保留我们的独立列表分组和日期分组，不把所有列表强行合并为一个活动。

桌面版 Chrome 同步、驱动兼容修复和进度哨兵均保留。WebUI 不复用桌面登录配置，进度哨兵目前仍为桌面版功能。另补充 WebUI 写盘失败时的状态回滚，避免页面显示已切换账号/配置而磁盘仍保留旧值。

发布包目前使用 ad-hoc 签名，未做 Apple notarization。只应从本仓库 Release 下载，并先核对 Release 中提供的 SHA-256。

## 上游 dev 跟进（2026-10-30）

核对时上游 `main` 仍为 `0200d60`；本轮继续整合 `dev` 分支到 [`1763d44e0ca5eb0aef2f4ff24a36b6f49100ddd2`](https://github.com/mi0e/BiliBiliDropsMiner/commit/1763d44e0ca5eb0aef2f4ff24a36b6f49100ddd2)（2026-10-24）。这是开发分支提交跟进，不代表上游发布了新的正式版。

- `a39b173`、`e0b01a4`：精简 Nuitka 的 Selenium 依赖，新增可取消的驱动准备进度提示。
- `2d23e2c`、`ba8a691`：请求异常中的敏感参数脱敏、GUI 配置原子保存、统一房间/线程数量限制、连接错峰及停止状态修复，补齐 lint/test CI。
- `1763d44`：浏览器自动获取可结束重试，页面加载超时后继续等待用户操作，残留会话停止信号与测试清理修复。

合并时保留本 fork 的驱动主版本核对、Windows 缓存优先和有界联网匹配、命令行扩展加载规避 `about:blank` 卡住、Chrome Native Messaging、进度哨兵和单任务低内存构建。WebUI 配置/扫码写盘失败回滚沿用此前实现。Windows 测试增加了 Qt 对象树的显式回收，避免直接 GC 引发原生堆损坏。

停止超出等待预算后，GUI/WebUI 会显示“停止未完成”，保留残留连接跟踪并禁止再次启动；连接释放后恢复为已停止，持续无法释放时提示重启程序/服务。

## 上游 v1.7.2 跟进（2026-12-02）

本轮从 `1763d44` 跟进到上游 `main` 的 [`f14de37b0517c3f9e72c6efcb8330ea7f4a0cec4`](https://github.com/mi0e/BiliBiliDropsMiner/commit/f14de37b0517c3f9e72c6efcb8330ea7f4a0cec4)（2026-11-24，标签 `v1.7.2`）。上次整合的 dev 修复现已进入上游正式主分支。本 fork 的 `v1.7.2` 包含这些更新及下述桌面增强功能，Windows/macOS 发行包由对应标签的源码构建。

- `e9b2399`：通知地址不再在 `&` 处截断；缺失或无法识别的领奖状态不再当作可领取；登录复检的等待时间不再随会话数量线性增长。
- `09339ef`：合并 WBI 签名请求入口，保留签名、限频和重试逻辑，移除不再使用的弹幕服务器代码。
- `99d64ff`：清理无调用方的 GUI 浏览器包装方法和空 CDP 会话；本 fork 仍用于房间号 Enter 快捷键的浏览器入口继续保留。
- `6f1dddb`：WebUI 统一字段保存和失败回滚；继续保留本 fork 在扫码保存失败时关闭二维码会话的处理。
- `c7ef3f4`：新增“关于”入口，显示当前构建版本、渠道及本 fork 的主页/反馈/发布链接；启停按钮随运行、停止中、残留连接和完全停止状态切换。

Chrome 同步、任务分组、进度哨兵、Windows 驱动校验及低内存构建均保留。对“关于”按钮使用本 fork 的中性配色与紧凑布局，保持最小窗口下展开日志不溢出。补充了通知地址在 CLI/GUI（含热更新）中的完整传递、签名请求格式、残留会话按钮状态和 fork 链接回归测试。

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

浏览器准备时显示当前阶段和已等待时间，可取消；驱动管理器不提供可靠的下载百分比。Windows 保留先查本机缓存（最多 10 秒）、再联网匹配（最多 30 秒）的流程，并拒绝主版本不匹配的驱动；其他平台的驱动准备最多等待 6 分钟。浏览器页面加载超过 30 秒不会直接判为获取失败，仍可在页面中操作。准备完成后若要结束捕获，可关闭该浏览器窗口，或再次点击浏览器获取并确认结束上次操作。

浏览器模式先解析页面 HTML，再尝试点击 DAY 标签读取 `totalv2` 请求和运行时状态。即使临时扩展未回传 HTML，也可通过 WebDriver 读取页面源码。

- 多个 DAY：弹出任务组选择框。
- 同一 DAY 多个任务：写入逗号分隔的多个 ID。
- 无 DAY 标签：解析独立任务列表；只有一组时直接回填。
- 未检测到任务：确认该直播间当前存在掉宝活动后重试。

`totalv2` 是已知任务 ID 的进度查询接口；任务 ID 本身来自直播活动页面的数据和标签交互，而不是通过房间号直接查询 `totalv2` 得到。

## 进度哨兵：确认挂机是否有效

启动后，任务区域显示观察摘要；点击“进度诊断”可查看每个任务/奖励阶段的增长、状态和预计达标时间。它只复用已有任务查询结果，不增加网络请求，不自动调高线程数，也不改变领奖或停止行为。

- **用真实进度估算**：至少 3 次有效采样、跨度至少 60 秒且出现增长后，才根据近期斜率估算。样本窗口最多 15 分钟、60 个点。每个任务使用原始单位，绝不将不同任务的进度相加。
- **区分停滞与断联**：数据新鲜时，未完成目标持续无增长超过 `max(300 秒, 3 × 查询间隔)` 提醒核查；刷新失败或超过 `max(90 秒, 2 × 查询间隔)` 未成功响应，则显示数据不可用，不推断挂机无效。
- **防止错误继承**：修改 Cookie、房间或任务、重新启动都会开始新观察段；旧请求不会混入新观察段。进度回退/目标变化会重建该目标的基线，网络恢复后重新收集速率样本。
- **可分享诊断**：详情中的“导出脱敏报告”只写入数值、状态和本地目标序号，不含 Cookie、UID、房间/任务 ID、原始任务名称、URL 或日志。报告只在你选择保存时写盘。

观察记录保存在内存中，停止后可继续查看本段结果，关闭应用后不保留。没有任务 ID 时不会做任务进度诊断。预计时间是趋势参考，不保证活动结算或奖励到账；关注、分享等手动任务也可能持续无增长，应在官方页面确认，不能仅凭提醒认定账号风控。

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

CLI 的 `--threads` 范围为 1–128，默认 1；最多 16 个房间。重连延迟默认 8 秒，任务查询间隔默认 30 秒。`--disable-task-notify` 关闭完成通知，`--no-color` 关闭彩色日志，`-v` / `--verbose` 开启调试日志。

### 通知地址

GUI 通知栏及 CLI 的 `--notify-urls` 支持逗号或换行分隔多个地址，URL 中的 `&` 查询参数会完整保留：

- Gotify：`gotify://host/token`，HTTPS 使用 `gotifys://host/token`，可加 `?priority=5`。
- Server 酱：`schan://SendKey`。
- 企业微信群机器人：`wecombot://key`，也可使用完整 webhook URL。
- 企业微信应用：`wxwork://corpid/agentid/secret/?to=@all`。

以上为内置支持。其他格式在源码环境可交由 Apprise 处理；当前打包脚本不包含 Apprise。通知地址中可能含密钥，请勿公开分享。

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

## 可选 WebUI / Docker

桌面版不会自动启动 Web 服务。WebUI 无需 Qt、Chrome 插件或 WebDriver；任务发现仅使用静态网页，失败时可手动填写任务 ID。

```powershell
python -m pip install -r requirements-web.txt
python bilibili_web.py
```

默认访问 `http://127.0.0.1:23333`，未设置密码时仅应在可信本机使用。可通过环境变量 `WEB_PASSWORD` 设置管理密码，用户名固定为 `admin`；`WEB_HOST`、`WEB_PORT` 控制监听地址和端口。凭据以明文保存在独立的 `web-data/web-state.json`，可用 `WEB_DATA_DIR` 指定目录；不要分享此目录。仅支持一个服务进程，勿使用多个 Uvicorn worker。

安装 Docker 后也可执行：

```powershell
docker compose up -d --build
```

Compose 默认仅发布到本机 `127.0.0.1:23333`，使用 `miner-data` 卷持久化，容器以非 root 用户运行。可在未纳入版本管理的 `.env` 中设置 `WEB_PASSWORD`。若要开放到局域网或通过代理访问，务必设置强密码，并使用 HTTPS 或受信任的安全隧道；HTTP Basic 认证本身不加密传输，不要直接暴露到公网。

停止容器使用 `docker compose down`；不要加 `-v`，除非确实要删除保存的登录凭据和配置。WebUI 没有桌面版“自动领取”开关，领奖需手动触发。

## 测试

```bash
python -m pip install -r requirements.txt -r requirements-web.txt -r requirements-dev.txt
python -m ruff check .
python -m pytest tests -q
```

测试覆盖 Cookie 持久化、Chrome 配套扩展、Native Messaging、直播页任务分组解析、GUI 状态和既有任务逻辑。
安装 `requirements-web.txt` 后，同一命令还会运行 WebUI 鉴权、持久化、后台进度、运行中任务切换及停止竞态测试；未安装时 Web 测试会跳过。推荐使用 pytest，以加载共享的无显示 Qt 设置及主线程对象清理；Windows 会跳过仅针对 POSIX 文件权限的用例。

可选的真实浏览器冒烟测试：`python tests/packaged_selenium_smoke.py chrome edge`。需要已安装对应浏览器及可用驱动，使用临时 Profile、本地页面和虚构 Cookie，不使用真实账号；本轮未运行该测试，也未重新编译发行包。

Nuitka 现在只显式包含 Selenium 的 Chrome/Edge 入口并跟随其依赖，排除版本化 DevTools 和其他平台的 Selenium Manager。构建仍使用 `--jobs=1 --low-memory`，保留本平台驱动管理器和 Chrome 配套扩展；依赖报告输出到 `dist-nuitka/<入口文件名>-report.xml`，实际体积和编译耗时需在后续构建中验证。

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
