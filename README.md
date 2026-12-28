<p align="center">
  <img src="assets/icon.png" width="96" alt="EXIT CHECK">
</p>

<h1 align="center">EXIT CHECK</h1>

<p align="center">机场节点出口体检 —— 输入订阅链接，逐个节点实测真实出口 IP、归属、延迟与 Google 地区判定</p>

---

## 为什么需要它

同一个机场，节点名字叫「美国」，实际出口可能在香港；IP 库显示在德国，Google 却判成 CN/HK —— 导致 Antigravity 等工具报 `User location is not supported`。

EXIT CHECK 把这件事变成一张表：

| 节点 | 出口 IP | 归属 | 延迟 | Google 判定 |
|---|---|---|---|---|
| 🇩🇪 德国02[直连] | 64.118.158.201 | 德国 · AS138997 | 1533 ms | ✅ 可用 |
| 🇯🇵 日本A[BGP] | 216.195.204.250 | 日本 · AS138997 | 2038 ms | ❌ 地区受限 |
| 🇸🇬 新加坡02[直连] | — | — | — | ⚠️ 超时 |

## 功能

- **真实出口 IP**：经每个节点实际发出请求，回显服务看到的 IP，不是节点服务器地址
- **归属与 ASN**：城市、国家、ASN、组织（ipinfo / ip.sb / ipapi 多源兜底）
- **延迟**：出口请求的往返毫秒数
- **Google 地区判定**：请求 google.com，看是否 302 到 google.com.hk（Antigravity 报错的根源）
- **Clash Verge 一键导入**：只读 Clash Verge 的订阅列表，一键填入或扫描，不修改 Clash Verge 任何配置
- **我的订阅**：链接与上次扫描结果保存在本机浏览器（localStorage），关掉再开还在；支持重命名、删除、清空
- **实时进度 / 筛选 / 搜索 / 排序 / 详情 / 导出 CSV**
- **纯本地**：服务只监听 `127.0.0.1`，不上传任何数据

## 下载与使用（Windows）

1. 到 [Releases](../../releases) 下载 `ExitCheck-win64.zip`，**解压整个文件夹**（`ExitCheck.exe` 与 `_internal` 必须在一起）
2. 需要本机有 mihomo 内核（Clash Verge 自带）：
   - 自动检测常见安装位置（`Clash Verge` 安装目录里的 `verge-mihomo.exe`）
   - 也可以把 `verge-mihomo.exe` / `mihomo.exe` 放到 `ExitCheck.exe` 同目录
   - 或点击界面右上角状态徽章，填入内核路径
   - 或设置环境变量 `EXITCHECK_CORE`
3. 双击 `ExitCheck.exe`，会自动打开浏览器 `http://127.0.0.1:8787/`
4. 粘贴订阅链接 → 点「开始扫描」；或点「我的订阅」右侧的「从 Clash Verge 导入」

> 首次运行 Windows 可能弹出「未知发布者 / SmartScreen」提示（未做代码签名），选择「更多信息 → 仍要运行」即可。

### 从 Clash Verge 导入

点「从 Clash Verge 导入」，会读取 `%APPDATA%\io.github.clash-verge-rev.clash-verge-rev\profiles.yaml` 里的远程订阅列表（只读），显示名称与域名，点「填入」或「扫描」即可。

## 订阅格式

- ✅ Clash YAML（含 `proxies:` 列表）—— 优先用 Clash 系 UA 拉取，自动拿到
- ✅ base64 节点串 / sing-box JSON —— 需要本机存在 HiddifyCli（`HiddifyCli.exe parse` 做转换），没有时会提示无法识别

## 工作原理

```
订阅链接
  → 下载订阅（先直连，失败再走系统代理）
  → 解析节点（Clash YAML 用 PyYAML；其它格式借 HiddifyCli 转换）
  → 每个节点：生成只含该节点的临时 Clash 配置，用 mihomo 内核在本地随机端口起一个独立实例（并发 6）
  → 经它请求 ipify / ipinfo 拿出口 IP 与归属 → 请求 google.com 看是否 302 到 google.com.hk
  → 汇总返回页面；每个节点测完立即关闭临时实例
```

全程不会动你正在用的 Clash Verge（它的 7897 端口、当前节点、配置都不碰）。

## 从源码运行

```bash
pip install -r requirements.txt
python app.py --open
```

或者双击 `start.bat`（有 Python 环境时；如果同目录有打包好的 `ExitCheck.exe` 会优先用它）。

## 构建 EXE

```bat
build.bat
```

产物：`dist\ExitCheck\ExitCheck.exe` 和 `ExitCheck-win64.zip`。
推 `v*` 标签后，GitHub Actions 会自动构建并创建 Release。

## 项目结构

```
app.py          入口（选端口、启动服务、打开浏览器）
server.py       本地 HTTP 服务（127.0.0.1:8787）+ 扫描 API + Clash Verge 订阅列表
probe.py        探测引擎（订阅抓取/解析、逐节点 mihomo 实例、出口 IP 与 Google 判定）
index.html      前端（单文件）
assets/         图标
.github/workflows/build.yml   自动构建与发布
```

## 常见问题

- **提示「本地引擎未连接」**：请启动 `ExitCheck.exe`（或用 `python app.py --open`），不要直接双击 `index.html`
- **提示「内核缺失」**：点击右上角徽章设置 mihomo 内核路径，或把 `mihomo.exe` 放到 exe 同目录
- **某个节点一直「测速中」**：每个节点独立超时（出口探测 8s、Google 判定 9s），最终会标成超时；全部扫完约 1 分钟（35 个节点）
- **换端口**：`ExitCheck.exe --port 8790` 或 `python app.py --port 8790`
- **不自动打开浏览器**：加 `--no-open`

## License

[MIT](LICENSE)。本项目不包含 mihomo 内核二进制；mihomo 由 Clash Verge 提供或用户自行放置，遵循其各自许可证（mihomo 为 GPL-3.0）。

## 更新日志

- **v1.1.4** — 不再自动拉起默认浏览器（避免 Edge 的“管理员权限冲突”提示，点 Yes 会重启 Edge 并关掉已打开的标签页）；启动后地址自动复制到剪贴板，在控制窗口点「在浏览器打开」或把地址粘到浏览器即可
- **v1.1.3** — 界面改用 Edge 的独立 app 窗口（独立 profile）打开，不再借用你正在用的 Edge 实例，避免 “existing instance is running with elevated privileges” 的重启提示（点 Yes 会关掉你已打开的标签页）；控制窗口按钮改为「打开窗口」
- **v1.1.2** — 桌面模式：双击 EXE 后会显示一个小的控制窗口（打开浏览器 / 复制地址 / 退出）；已有实例在运行时再次双击会直接打开浏览器，不再重复启动多个服务
- **v1.1.1** — 修复探测实例的节点域名解析：改用 DoH（dns.alidns.com / doh.pub / 223.5.5.5）并设置 `proxy-server-nameserver`，解决部分网络下 UDP 53 被拦导致所有节点「超时」的问题
- **v1.1.0** — 首个公开版本：Clash Verge mihomo 内核探测、Clash Verge 订阅导入、真实出口 IP / 归属 / 延迟 / Google 判定
