# v1.7.2

跟进 mi0e/BiliBiliDropsMiner 上游 v1.7.2（f14de37），保留本 fork 的桌面增强功能。

## 新增与改进

- 新增进度哨兵：观察任务实际增长、估算达标时间、区分停滞与数据不可用，并导出脱敏诊断报告。
- 整合 Docker/WebUI：扫码登录、任务发现与选择、运行控制、进度查看和领奖；WebUI 使用独立配置。
- 保留 Chrome 插件与 Native Messaging Cookie 同步、Cookie 持久化、静态任务 ID 获取及浏览器后备流程。
- Windows 浏览器驱动校验主版本，优先使用匹配缓存；驱动准备支持进度提示和取消。
- 修复通知地址含 `&` 时被截断、未知领奖状态误判、停止后残留连接及配置保存失败状态不一致的问题。
- 新增“关于”入口，展示本 fork 的版本与链接；改善运行、停止中及停止未完成时的按钮状态。
- Windows Nuitka 构建保持单任务、低内存设置，并精简 Selenium 编译依赖。

## 下载与运行

- Windows：下载 `bilibili-drops-miner-win-v1.7.2.zip`，完整解压后运行 `Bilibili Drops Miner.exe`，保留同目录依赖文件。
- macOS：下载 `bilibili-drops-miner-mac-v1.7.2.zip`，解压后将应用移入 Applications。应用使用 ad-hoc 签名，未做 Apple notarization。
- Docker/WebUI：按仓库 README 从源码部署；桌面压缩包不包含 WebUI 服务入口。
- `SHA256SUMS.txt` 提供发行压缩包的 SHA-256 校验值。

发布验证包含自动化测试与双平台构建；不代表已使用真实 Bilibili 账号完成浏览器登录、任务获取或领奖的端到端实测。
