# osu-insight

分析 osu! 玩家成绩与实力的原生桌面应用（Windows EXE，可选浏览器前端）。输入一个用户名，把它拆成三层看：

- **成绩层**：官方 pp、排名、Top 200、每个成绩的真实 pp；
- **能力层**：Aim / Speed / Reading 三维 pp 模型 + 风格原型；
- **潜力层**：表现分重算对账、FC 缺口、近况、推荐（Phase 2+）。

![osu-insight 主界面](docs/screenshot.png)
>
> 当前状态：**Phase 0/1 + 官方 C# 引擎 + 本地 lazer/stable 合并分析 + Windows 桌面版已实现**。搜索玩家或分析本地成绩；真实玩家 API 分析需要 osu! OAuth 应用（桌面版首次使用引导可直接绑定）。
>
> 详细设计、数据源核对与风险分析见 [可行性分析与架构设计](docs/可行性分析与架构设计.md)。
>
> 用官方 C# 引擎（ppy/osu NuGet）对本地成绩算 pp 的可行性，见 [本地成绩 + ppy/osu 计算 pp](docs/本地成绩与ppy-osu计算pp可行性.md)。

## 快速开始

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev,desktop]"

# 原生桌面窗口（默认：不打开浏览器、不启动 HTTP 服务、不占端口）
.\.venv\Scripts\python.exe run_app.py

# 可选：浏览器版（FastAPI + http://127.0.0.1:8000，供调试/回退）
.\.venv\Scripts\python.exe run_app.py --web
```

主界面只有两个入口：

- **搜索框 + 搜索键**：输入 osu! 用户名（或 `@用户名`），拉取官方 best 200 并分析；
- **分析本地成绩**：合并读取本机 osu!lazer（`client.realm`）与 osu!stable（`scores.db`）的本地成绩，重算 pp。

![主界面](docs/screenshot-home.png)

顶部栏品牌标题右侧依次是 **浅色/深色** 切换按钮和 **语言** 按钮（简体中文 ▼ → 简体中文 / 繁體中文 / English）；最右侧是算法信息和「设置」，结果页还有 **✕** 按钮返回主页。主题与语言会立即生效并保存到数据目录的 `settings.json`，下次启动沿用（默认：深色 + 简体中文）。

- 本地结果页仍可切换 **仅官方计分 / 包含全部成绩**，并可切换本机多个 player；
- 表格里多了 **平台** 列（`stable` / `lazer`），位于 SR 之前；
- 搜索或重算过程中点 ✕ 回主页后，后台任务完成也不会把页面强行拉回结果页。

演示数据不是真实玩家：**8 张真实 ranked 谱面 + 合成成绩 + rosu-pp 4.0.2（2025-10 算法）**。
它的用途是把整条 pipeline 和 UI 跑通，界面里会明确标注；网页版可通过 `#/player?user=demo_player` 访问，桌面版直接搜索 `demo_player`。

> 界面有两种前端，共用同一套 Python 分析核心：
> - **原生桌面窗口（默认）**：`desktop/` + `app/local_api.py`，进程内直接调用 `app/services.py`（2B，无 HTTP、无浏览器、无端口）；
> - **浏览器版（可选）**：`web/` + `app/main.py`（FastAPI），用 `--web` 启用，也可单独 `uvicorn app.main:app`。

## 桌面版（Windows EXE，原生窗口，不依赖浏览器）

不需要安装 Python / .NET：把 `dist\osu-insight\` 整个文件夹拷走，双击 `osu-insight.exe` 即可打开**原生桌面窗口**（Qt Widgets，不是浏览器，也不启动本地 HTTP 服务/端口，无控制台窗口）。

![桌面版主界面](docs/screenshot-qt-home.png)

![本地成绩（原生界面）](docs/screenshot-qt-local.png)

**首次使用引导**（首次启动自动弹出；以后随时可点右上角 **设置** 重新打开）：

![首次使用引导（原生对话框）](docs/screenshot-qt-setup.png)

1. 绑定 osu! API：打开 osu! OAuth 应用页面新建应用，填入 Client ID / Client Secret，点 **保存并测试**（先向 osu! 验证凭据，成功后才写入本机）。凭据只保存在 `%LOCALAPPDATA%\osu-insight\settings.json`；
2. 本地成绩状态：自动检测 `%APPDATA%\osu\client.realm`（lazer）与 `%LOCALAPPDATA%\osu!\scores.db`（stable），并显示官方 pp 引擎是否就绪；
3. 点 **稍后设置** 也可以：先用「分析本地成绩」，之后在「设置」里再绑定 API。

说明：

- 桌面版自带：Python 运行时、PySide6/Qt、官方 pp 引擎（`osu-pp-bridge.exe`，self-contained，无需 .NET）和公开谱面标签元数据缓存（`related_tags.json`）；
- **发布包不包含 `.osu` 谱面文件**：本地 lazer 首次分析会把用户自己 lazer 的谱面导出到本机 `data/offline_maps`，stable 会扫描本机 `Songs`；仍缺的谱面才从 `osu.ppy.sh` 按需下载并缓存。API 分析会按需下载谱面；首次分析需要联网；
- 发布包不包含 `.env`、数据库、任何玩家的本地分析数据，也不包含 API 凭据；
- 数据目录：`%LOCALAPPDATA%\osu-insight\`（`data/` 数据库与本地分析结果、`settings.json`、`logs/launcher.log`、`logs/app.log`）。可用环境变量 `OSU_INSIGHT_HOME` 指定其它目录（便携模式）；
- 关闭应用窗口即退出；没有控制台窗口。遇到异常会弹出错误框，详情写入 `logs/app.log`；
- 首次点「分析本地成绩」时若还没有本地索引，会自动**扫描 `client.realm` 的全部玩家**并导入（本机约 1–2 分钟）；
- 本地 banner 的统计随口径切换：**仅官方计分** = `计分 1,318 · 2,015 不计`；**包含全部成绩** = `计分 3,226 · 107 不计`（计分 + 不计 = 游玩次数）；
- 需要浏览器版/调试时可以运行 `osu-insight.exe --web`（启动 FastAPI 并打开浏览器）；默认路径不需要它；
- 构建自检：`osu-insight.exe --qt-selftest <目录>` 会离屏渲染主界面/本地页/筛选/引导截图（用于验证打包后的 Qt 能正常渲染）。

**技术上如何做到不依赖网页**：桌面端是 Qt Widgets 界面（`desktop/`），默认通过进程内的 `app/local_api.py` 直接调用 `app/services.py` / `app/jobs.py`（2B：无 FastAPI、无 HTTP、无端口）；FastAPI（`app/main.py`）与 `web/` 仍保留为可选的浏览器前端/调试入口（`--web`）。两条前端共用同一套分析服务，避免两套逻辑漂移。

![模组筛选（原生对话框）](docs/screenshot-qt-mod.png)

![模组筛选结果（原生界面）](docs/screenshot-qt-filter.png)

构建（源码）：

```powershell
# 测试 + 发布 self-contained 官方引擎 + PySide6/PyInstaller 打包
.\scripts\build_exe.ps1
# 可选：同时打 zip（dist\osu-insight-win64.zip）
.\scripts\build_exe.ps1 -SkipTests -SkipBridge -Zip
```

产物：`dist\osu-insight\osu-insight.exe`（约 330 MB 的整个文件夹，其中 193 MB 是官方 pp 引擎，其余主要是 Python 运行时 + Qt；不再内置谱面缓存）；发布压缩包另含 README、docs 截图与第三方声明。

桌面版入口是 [run_app.py](run_app.py)、界面在 [desktop/](desktop/)、打包配置是 [osu-insight.spec](osu-insight.spec)，构建脚本是 [scripts/build_exe.ps1](scripts/build_exe.ps1)。

### 发布前检查（重要）

- 发布包 **不应包含** `.env`、`settings.json`、`data/osu_insight.db`、`data/local_players/`、`data/local_official.json` 或任何 `.osu` 谱面文件；`osu-insight.spec` 已只打包 `web/`、`demo/`、`related_tags.json`、bridge 与运行时，`scripts/build_exe.ps1` 不会把本机 `data/` 或 `.env` 复制进包；
- `data/related_tags.json` 是公开谱面标签元数据缓存（约 0.2 MB，716 个 mapset），启动时会合并进本机缓存；可用 `scripts/fetch_related_tags.py` 更新；
- `.env` / API 凭据只留在开发者本机，用户在自己的 `%LOCALAPPDATA%\osu-insight\settings.json` 中绑定；不要把自己的设置文件或数据库发给别人；
- 当前 EXE **未做代码签名**，Windows SmartScreen 可能提示未知发布者；正式公开发布建议用代码签名证书签名；
- 项目源码已采用 **MIT License**（见 [LICENSE](LICENSE)）；第三方组件完整清单见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)、[licenses/PYTHON-PACKAGES.md](licenses/PYTHON-PACKAGES.md)、[licenses/NUGET-PACKAGES.md](licenses/NUGET-PACKAGES.md)；
- **`ppy.osu.Game.Resources` 与 osu! wiki 的 Mod 图标均为 CC BY-NC 4.0（非商业）**，因此整个 release 按非商业粉丝项目发布；商业使用前必须分别取得授权/处理这些资源；
- Qt/PySide6 使用 LGPL-3.0 选项；`licenses/QT-NOTICE.md` 已填联系方式 **18657108780@163.com**、Qt 官方源码位置和 LGPL 源码提供声明；Qt 官方第三方归属已附在 `licenses/QT-THIRD-PARTY.md` / `.html`（27 个模块、279 个组件）；
- 第三方许可清单可由 `scripts/generate_third_party_notices.py` 重新生成（升级 Python/NuGet 依赖后重新运行）；
- 应用是非官方 osu! 粉丝项目，发布时保留「与 osu! / ppy Pty Ltd 无隶属关系」声明；不要打包或抓取 `data.ppy.sh`（本项目不使用它）；
- 首次分析全新玩家仍需联网下载缺失谱面/补全 tags，受 osu! API 限速影响；已缓存数据在本机复用；本地 lazer 用户会优先导出自有谱面，不需要重新下载这些图；
- 发布压缩包会附带 `dist/osu-insight-win64.zip.sha256` 校验值；`--qt-selftest` 可用于验证打包后 Qt 能离屏渲染。

### 外观与语言

![浅色模式（简体中文）](docs/screenshot-light-zh.png)

- **浅色 / 深色**：点标题右侧的「浅色」/「深色」按钮即时切换；卡片、表格、雷达/柱状/折线/分布图、弹窗、首次引导都会跟随主题；
- **语言**：点旁边的「简体中文 ▼」选择 **简体中文 / 繁體中文 / English**；所有原生界面文案（含后端的警告、任务进度、错误提示）即时切换，当前页面/数据/筛选结果/排序不会丢；切换时正在运行的分析或本地导入仍会继续并正常完成；
- 选择保存在 `%LOCALAPPDATA%\osu-insight\settings.json` 的 `theme` / `language` 字段；
- 机器翻译边界：English 文案为人工编写；繁體中文由简体字符 + 常用词汇表转换（如 设置→設定、本地→本機、数据→資料）；极少数仅出现在数据里的自定义文本（例如谱面标题）按原样显示；
- 可选的浏览器版（`--web`）仍只有深色 + 简体中文（主题/语言未加）；本轮的数据修正（月度含 bonus、本地隐藏排名走势、三维技能模型 ACC/BONUS 单列、Top 200 的 Acc pp / IF FC 列、中位数标注）已同步到网页版。

![English · light](docs/screenshot-light-en.png)

![繁體中文 · dark](docs/screenshot-dark-tw.png)

### 与 HTML 版样式对齐（2026-12-27）

- 深色配色直接取自 `web/style.css`（`--bg #0b0c10`、`--text #eef0f7`、`--muted #99a1b7`、`--pink-soft #ff9ac6`、`--blue #66ccff`、`--line #272b3a`）；页面背景加上了同款粉/蓝/绿柔光，卡片使用同款半透明渐变；
- 顶栏品牌改为 `osu!<pink>insight</pink>` + `beta` 徽章；卡片圆角 16px、内边距 20px、指标卡 13px、胶囊/筛选标签 6px、输入框 10px、按钮统一 10px 小圆角；
- 字号/粗体对齐：主标题 54px/800、卡片标题 16px/700、指标标题 11px/500、指标值 19px/750、玩家名 27px/800、大 pp 42px/800、主按钮 16px/700；表格 pp 列粉色加粗、miss 非零红色加粗、地图标题加粗；
- 本地横幅由粉色改为 HTML 的蓝色体系，模式切换为蓝底胶囊；本地玩家头像为 58px 圆角方块渐变；**API 玩家头像从 `avatar_url` 异步下载，圆角显示并缓存到 `data/avatars/`**（下载失败或离线时回退到首字母渐变）；筛选模组按钮改为 pink small 样式；
- 图表配色对齐：月度曲线为蓝色折线 + 面积填充（排名曲线仍为粉色）；SR/PP 分布曲线为蓝色 + 面积、橙色中位线与「中位数 x.x★」标注、粉色峰值「峰值 x.x★ · y%」；雷达图为粉色外框 + 浅填充、蓝色中心虚线、顶点百分比粉色、中心点为蓝/粉，柱状图标签/数值改为 muted 灰；
- 本地成绩不再显示「排名走势」卡片（本地没有 osu! 资料页的 rank_history）；API 模式保留，且横轴改为日期（`rank_history` 从旧到新排序，90 天；旧缓存按 `meta.generated_at` 自动补日期）；

### 交互与性能（2026-12-27）

- **本地分析秒开**：点击「分析本地成绩」时，如果已有的 `local_players/<id>/official.json` 比 `client.realm` / `scores.db` 新，直接加载缓存（约 0.3–0.5 秒），不再每次跑官方引擎；Realm 或 stable 数据库有更新时会自动重算，也可以点玩家卡片的 ↻ 强制重算；
- **不再弹终端窗口**：所有子进程（官方 bridge、CLI 子进程、稳定库读取）在 Windows 上都用 `CREATE_NO_WINDOW` 启动；
- **主题 / 统计范围切换无闪烁**：切换主题时只原地更新样式与当前页，不再重建整个窗口；统计范围 / 玩家切换时禁用中间重绘；语言切换重建时同样不产生中间帧；
- 语言切换仍会重建一次界面（文案全部更新），但已去掉最重的那段仪表盘重复重绘；
- **Top 200 表格提速**：平台 / Mods 胶囊改用 `QStyledItemDelegate` 直接绘制（不再每行创建 4 个 holder/pill 控件），仪表盘渲染约从 0.65s 降到 0.25s，主题重刷约 1.5s → 0.5s，统计范围切换约 0.65s → 0.25s；
- **Mods 列加宽**（80 → 100px），`HDNCNFAL` 等 8 字符组合可完整显示；筛选结果表的 Mods 列也加宽到 112px；
- **SR 列 52 → 72px**，用官方 osu! 星数光谱绘制圆角实心气泡：6★ 左右紫底黑字、9★ 黑底黄字；文字按当前官方 `ForStarDifficultyText`：<6.5★ 黑色 75% 不透明度、6.5–<9★ `Orange1 #ffd966`、≥9★ 走官方文字渐变 `#f6f05c → #ff8068(9.9) → #ff4e6f(10.6) → #c645b8(11.5) → #6563de(12.4)`（9.1★ 起就是这条渐变色，不再固定黄色）；
- **Top 200 行高 46 → 80px**，谱面标题与 `artist · [version]` 允许换行（副行 11.5px），长标题/长艺术家不再被截断；
- 主页搜索框上方的小字改为整行居中，修复此前因 `max-width` 左对齐导致观感偏左的问题。
- **API 首次分析提速**：官方 bridge 可用时，API 分析不再逐张请求 `/beatmaps/{id}/attributes`（Top 200 最多 200 次、每次受 60 次/分钟限制）；bridge 在计算 pp 分量时已同时返回 `stars/aim/speed/reading/flashlight/slider_factor/max_combo`，直接复用这些难度属性。实测 mrekk（200 张图，tags/谱面缓存已热）从 API 读取到分析完成约 **22 秒**（取数与谱面 10.9s + bridge 9.3s）；冷谱面下载和缺失 tags 仍受网络限制；
- **tags 补全**在已有 716 个 mapset 缓存的基础上，缺失部分按 API 限制并发补全（4 并发，约 60 请求/分钟），现有 API 玩家读取时即时应用；
- 排名走势悬停的排名改为整数显示（去掉 `.00`）；

## 分析真实玩家

- **桌面版**：首次启动的「首次使用引导」或右上角「设置」里填入 Client ID / Client Secret，保存并测试即可（写入本机 `settings.json`，无需手改 `.env`）。
- **源码运行**：

1. 打开 <https://osu.ppy.sh/home/account/edit#new-oauth-application>，新建 OAuth 应用。
   - 名称随意；回调填 `http://127.0.0.1:8000/callback`（只用 client credentials 时回调不参与流程）。
2. 复制 `.env.example` 为 `.env`，填入 `OSU_CLIENT_ID` / `OSU_CLIENT_SECRET`。
3. 重启 uvicorn，在搜索框输入 `@用户名`（或数字 id），点“分析”。

首次分析会抓 profile + Top 100 + 谱面 + 每个 `(谱面, mods)` 的难度属性，约 **40–80 个请求**，受 60 请求/分钟限制，通常 **1–2 分钟**。之后命中 SQLite 缓存，秒开。

> 本次实现环境没有 OAuth 凭据，真实 API 的完整链路（token → profile → top100 → beatmaps → attributes）由
> `tests/test_client.py` 用 `httpx.MockTransport` 回放验证。接入真实账号后，第一件事是看玩家卡右上角的
> **“对账”徽章**：Top 100 重算 pp 与官方 pp 的偏差应小于 1%。

## 已实现

- **主界面**：只有搜索框 + 「搜索」与「分析本地成绩」两个入口；结果页右上角 ✕ 返回主页；hash 路由（`#/player`、`#/local`），旧链接 `?user=` / `?local=1` 仍可用。
- osu! API v2 客户端：client credentials、token 自动刷新、全局 1 req/s 令牌桶、429/5xx 退避、`x-api-version: 20220705`。
- SQLite 存储与缓存：`users / snapshots / beatmaps / beatmap_difficulty / scores / analyses / jobs`。
- 采集：profile、**best 最多 200（2×100，取全部可得的最好成绩；不含 recent 最近游玩）**、批量谱面（50/批）、按 `(beatmap_id, mods_sig)` 共享的难度属性缓存。
- 分析：Aim / Speed / Reading 三元 pp 模型（Top 200 分量）、表现分（每图最佳加权 + bonus）对账、SR/BPM/AR 分布、排名历史。
- 任务：`POST /analyze` → job → 轮询进度 → 结果落库；重启时把 stale job 标失败。
- 桌面 UI：PySide6/Qt Widgets（`desktop/`）——主界面、卡片、Top 200 表、雷达/柱状/折线/分布图、模组筛选弹窗、首次使用引导，全部 QPainter 原生绘制；默认走进程内 `LocalApi`；支持 **深色/浅色主题** 与 **简体中文 / 繁體中文 / English** 即时切换；配色、字号/粗体、圆角、徽章、蓝色本地横幅与图表配色对齐 HTML 版。
- 可选浏览器前端：无构建、零 npm 依赖的暗色单页；三元图 / 柱状图 / 折线图用原生 SVG（`--web` 启用）。
- 官方 C# 引擎 POC：`tools/osu-pp-bridge` 引用 `ppy.osu.Game 2026.1204.0`，公开成绩对账 0.00 pp。
- 本地 lazer + stable 接入：`scripts/import_lazer.py` 读 `client.realm` 与 stable 的 `scores.db` + `osu!.db`，合并后跑官方引擎；Top 200 表带 `平台`（lazer / stable）列，显示总 pp 与 Aim/Speed/Reading 分量。
- 桌面版：PyInstaller 窗口化单文件夹 EXE（`run_app.py` + `osu-insight.spec`），自带 PySide6 与 self-contained 官方引擎（不内置谱面文件，按需下载/缓存）；首次启动自动弹出原生引导绑定 API / 检测本地路径，设置页可随时重开；默认不依赖浏览器/HTTP。
- 服务层：`app/services.py`（共享操作）+ `app/local_api.py`（桌面进程内后端，线程化任务）；`app/jobs.py` 的 `analyze_process` / `run_local_import` 供 FastAPI 与桌面端共用。
- 测试：104 个，含 mock 完整 API 链路、扩展采集、缓存命中、并发下载、Top 200 表、模组/平台筛选、CL 忽略与 tags 分母、tags 自动补全/缓存合并、官方总分/准确率公式、API 平台判定、模组图标、stable 数据库解析、设置持久化、i18n 覆盖、主题切换、服务层/本地 API/本地任务外键回归、月度 bonus 与三维 pp 拆分（ACC/BONUS 单列）。

## API（FastAPI，可选；桌面版默认走进程内 LocalApi）

> 桌面版默认不启动这个服务；以下接口在 `--web` 模式或源码 `uvicorn app.main:app` 时可用。


| 方法 | 路径 | 说明 |
|---|---|---|
| `GET` | `/api/v1/meta` | 版本、算法 epoch、API 是否配置、演示是否可用、HOME 目录 |
| `GET` | `/api/v1/setup` | 首次使用引导状态：API 绑定、lazer/stable 路径、引擎就绪 |
| `POST` | `/api/v1/setup/api` | 验证并保存 osu! API 凭据（`{client_id, client_secret}`） |
| `POST` | `/api/v1/setup/onboarded` | 标记引导已完成 / 稍后设置 |
| `POST` | `/api/v1/players/{user}/analyze?demo=false` | 创建分析任务；`demo=true` 用演示数据 |
| `GET` | `/api/v1/jobs/{job_id}` | 任务状态 / 进度 / 错误 |
| `GET` | `/api/v1/players/{user}` | 最近一次分析结果 |
| `GET` | `/api/v1/local?mode=official\|all` | 本地 lazer 分析；`official` 仅官网计分，`all` 包含不可计成绩 |
| `GET` | `/api/v1/local/players` | 本地 player 列表（id / username / 成绩数） |
| `GET` | `/api/v1/local?player=<id>&mode=...` | 指定 player 的分析 |
| `GET` | `/api/v1/local/player` | 当前默认本地玩家与排除原因统计 |
| `POST` | `/api/v1/local/import` | 首次本地分析：扫描 Realm 的全部玩家并导入 |
| `POST` | `/api/v1/local/{player}/recompute` | 后台重跑本地脚本，重算该 player 的全部指标 |
| `GET` | `/api/v1/players/{user}/mod-filter?include=HR&exclude=DT&platform=all` | 模组/平台筛选 pp（API） |
| `GET` | `/api/v1/local/mod-filter?player=<id>&mode=...&include=HR&exclude=DT&platform=all` | 模组/平台筛选 pp（本地） |
| `GET` | `/api/v1/players/{user}/top-plays` | 仅 Top Plays |
| `GET` | `/api/v1/health` | 健康检查 |

`demo_player` 是内置演示用户名；其他用户名走真实 API。

## 目录

```
app/
  main.py              FastAPI 入口、路由、lifespan
  config.py            pydantic-settings（.env / settings.json）+ 可写 HOME
  bridge.py            官方 pp 引擎定位（self-contained exe / dotnet 回退）
  services.py          共享业务操作（meta / 本地分析读取 / 筛选 / 对账 / 玩家）
  local_api.py         桌面版进程内后端（无 HTTP）：读数据 + 线程化任务
  setup.py             首次使用引导：凭据验证、本地路径检测
  db.py                SQLite 访问 + schema 初始化
  ingest.py            API → Bundle（含难度缓存）
  jobs.py              异步分析任务
  demo.py              演示 Bundle 加载
  osu/
    auth.py            token + RateLimiter
    client.py          httpx 客户端 / 端点 / 重试
    mods.py            mods 规范化（NC→DT、DT@rate、显示顺序）
    parse.py           API 字段归一化
    map_cache.py       谱面解析 + 并发下载
    related_tags.py    beatmap related_tags 缓存读取
  analysis/
    features.py        单成绩特征
    skills3.py         三维 pp 分量聚合、三元图与 ACC 分量拆分
    monthly.py         月度 Top200 pp 曲线（加权和 + bonus）
    pp_components.py   API 分析时补算 pp_aim / pp_speed / pp_reading
    archetype.py       规则原型
    pipeline.py        分析结果组装
desktop/               原生桌面 UI（PySide6/Qt Widgets）
  app.py               应用入口、错误对话框、离屏自检截图
  main_window.py       主窗口 / 页面 / 表格 / 全部卡片
  widgets.py           卡片、pill、模组图标、雷达图、柱状图、折线图、分布图
  mod_dialog.py        模组筛选（✓/✗）与平台选择对话框
  setup_dialog.py      首次使用引导对话框
  theme.py             深色/浅色配色与 QSS
  i18n.py              界面翻译（英文表 + 后端消息模式）
  i18n_tw.py           生成的简→繁字符表（开发时由 scripts/generate_i18n_tw.py 生成）
web/                   可选浏览器前端（index.html / style.css / app.js；icons/mods/ 59 个模组图标）
tools/
  osu-pp-bridge/       官方 C# 引擎 POC（ppy.osu.Game 2026.1204.0）
scripts/
  build_exe.ps1        PyInstaller 打包脚本（可选打 zip）
  generate_i18n_tw.py  生成繁体字符表（开发时需要 pip install zhconv；运行时不需要）
  make_demo_bundle.py
  public_score_pp.py   公开成绩 → 官方 pp 对账
  import_lazer.py      单个 player：Realm → 官方 pp → local_*.json
  import_all_players.py 全部 player → data/local_players/ + 索引
  export_offline_maps.py lazer files → data/offline_maps/*.osu
  fetch_related_tags.py beatmap 页面 related_tags → data/related_tags.json
  reconcile_api.py     API top100 ↔ 官方引擎 pp 对账
docs/
  可行性分析与架构设计.md
  本地成绩与ppy-osu计算pp可行性.md
  schema.sql
run_app.py             桌面版入口（同步资源 + 启动 Qt 窗口；--web 走 FastAPI；--cli 供内部本地导入）
osu-insight.spec       PyInstaller 配置
poc/pp_probe.py        rosu-pp 性能/字段探针
demo/bundle.json       演示数据（真实谱面 + 合成成绩）
tests/                 104 个测试
```

## 测试

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

其中 `tests/test_client.py` 用 `httpx.MockTransport` 回放完整 API 链路，验证：
token → profile → top 100 → 批量谱面 → 按 mods 的属性 → 落库 → 二次请求命中缓存。

## 本地算 pp 的 POC

```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[demo]"
New-Item -ItemType Directory -Force data | Out-Null
Invoke-WebRequest https://osu.ppy.sh/osu/2785319 -OutFile data\2785319.osu
.\.venv\Scripts\python.exe poc\pp_probe.py
```

预期：解析 ~0.6 ms，单图难度 ~0.8 ms，单线程 ~1193 张图/秒。  
注意：这是 **2025-10 算法**，绝对值不能和线上 pp 直接对比。

## 官方 C# 引擎（精确 pp，POC 已通过）

`tools/osu-pp-bridge` 直接引用 `ppy.osu.Game 2026.1204.0`（与线上成绩处理服务一致），用本地 `.osu` + 成绩统计计算官方口径的 pp。不需要 API/OAuth。

```powershell
# 需要 .NET 10 SDK；本机已安装在 %LOCALAPPDATA%\Microsoft\dotnet
dotnet build tools/osu-pp-bridge

# 抓公开成绩页 → 下载 .osu → 算 pp → 与官网对比
python scripts/public_score_pp.py 7872075703
python scripts/public_score_pp.py 7507601719
```

已对账：

| score | mods | 官方 pp | bridge pp | 偏差 |
|---|---|---|---|---|
| `7872075703` | HR | 99.79 | 99.79 | **0.00** |
| `7507601719` | HDHR | 116.065 | 116.06 | **-0.00** |

本地 lazer 成绩读取：

```powershell
Copy-Item "$env:APPDATA\osu\client.realm" "$env:TEMP\client-copy.realm"
dotnet run --project tools/osu-pp-bridge -- --realm "$env:TEMP\client-copy.realm"
```

已从 `client.realm` 读出 **2,860 条**本地成绩；其中 `online_id=7872075703` 的 HR 成绩用 Realm 字段计算，同样得到 **99.79 pp**。

细节、输入格式、legacy 与 lazer 的差异见 [tools/osu-pp-bridge/README.md](tools/osu-pp-bridge/README.md)。

## 本地成绩（lazer + stable 合并）

![本地成绩 · 仅官方计分](docs/screenshot-local.png)

「分析本地成绩」会同时读两份本地数据并**合并**分析：

| 来源 | 文件 | 说明 |
|---|---|---|
| osu!lazer | `%APPDATA%\osu\client.realm` | 通过 `tools/osu-pp-bridge --realm` 读取，lazer 统计（great/ok/meh/miss…），按 **lazer 路径**算 pp |
| osu!stable | `%LOCALAPPDATA%\osu!\scores.db` + `osu!.db` | 解析 legacy 二进制数据库；用 `osu!.db` 的 MD5 → beatmap 映射（含状态、曲名、Songs 路径），按 **legacy 路径**（`is_legacy=true` + 原始 mods 位掩码 + 300/100/50/miss + total_score）算 pp |

- stable 的 `scores.db` 只保留每个玩家在本机打过的**本地成绩**；按 `username` 与 lazer player 匹配（大小写不敏感），只取 `mode=0`（osu!standard）；
- mods 位掩码会做 legacy 兼容：`DT+NC` 位同时出现时按 `NC` 显示、`SD+PF` 按 `PF`；`NC` 仍按 `DT` 参与 pp；
- 成绩资格复用官网口径：地图需 `Ranked/Approved`，`online_id > 0`，且 mods 在 pp 允许集合内（DA/RX/AP 等不计）；
- 未提交地图（`BeatmapID=0`，如练习图）会进入「包含全部成绩」但不算 official，用负的合成 beatmap id，表格中不给链接；
- 合并后按 `beatmap_id` 去重取最高 pp，再走和 lazer 完全相同的加权/bonus 公式；
- 结果里 `top_plays[].platform` 为 `stable` 或 `lazer`。

> 目前本机 stable 的 `scores.db` 只有 1 条成绩（`cYsmix - triangles [peppy]`，未提交地图，3.25 pp），所以它只出现在「包含全部成绩」里、进不了 Top 200；平台列当前大多显示 `lazer`。一旦用 stable 打出了足够高的成绩，就会带着 `stable` 徽章进入榜单。

真实数据（2026-12-26）：lazer 3,327 条 + stable 1 条 → official 计分 1,318 条 / all 可计算 3,223 条；Top 200 仍为 lazer 成绩。

本机 `client.realm` 里有 **8 个 player**（主号 `Uzsoft` 2,846 条，其余是少量导入/好友成绩）。一次性导入所有 player：

```powershell
python scripts/import_all_players.py
```

也可以只处理一个：

```powershell
python scripts/import_lazer.py --list-players
python scripts/import_lazer.py --player Uzsoft
```

`import_all_players.py` 会为每个 player 生成 `data/local_players/<id>/{official,all,player}.json`，并写 `data/local_players.json` 索引；应用 banner 里出现 **player 下拉框**（4 个有可分析成绩；其余没有 pp-eligible 成绩）。

完全离线图库（从 lazer `files` 导出 `.osu`，之后 import 不再访问网络）：

```powershell
python scripts/export_offline_maps.py
python scripts/import_all_players.py --offline
```

本机导出 **3,687** 张谱面，缺失 **0**；`--offline` 下 2,751 条成绩全部从 `data/offline_maps/` 解析，没有新增下载。

流程：选中 player → 过滤/映射谱面 → 批量调官方引擎 → 生成两种口径：

| 口径 | 成绩数 | 说明 |
|---|---|---|
| **仅官方计分** | **1,265** | `Ranked`/`Approved`、有 online score、标准 mods/默认速率 |
| **包含全部成绩** | **2,751** | 连同官网不计 pp 的成绩一起统计 |

本机结果（2026-11-14）：

| 指标 | 仅官方计分 | 包含全部成绩 |
|---|---|---|
| Top100 加权和 | **1,880 pp** | **2,799 pp**（仅参考） |
| 平均准确率 | 76.07% | 81.69% |
| Top play | 125.28 pp | 166.23 pp（`不计`：custom rate DT 1.1） |
| API pp 对账 | 6 条，0.00 ~ -0.01 | 同左（仅可计成绩） |

> 本地没有可计算的全球排名，因此不显示全球排名；`游玩次数` 显示总次数 **2,846**，下面单独显示 `计分成绩 1,265 条`（选择“包含全部成绩”时计分成绩为 2,748 条）。

> `AL` 是 **Alternate**，官网可计 pp；之前误把它当 unranked，排除了 177 条（其中 65 条在 API top100）。同时官方 best 是**每张图只取一个最佳成绩**，本地同图多次成绩需要先去重。修正后本地 Top100 加权和 **1,880.24**，与 API top100 **1,880.24 完全一致**。  
> 本地 `career` 再加 bonus 341 ≈ **2,221**；官方 2,280 的剩余差额来自账号 bonus/历史游玩口径，不是 Top100 缺失。  
> 本地「准确率」与官方总准确率同口径：对去重后的每图最佳成绩（按 pp 降序、最多 1000 条）做 `0.95^i` 加权平均（`accuracy_scope = "official-weighted"`）。实测本地 official 准确率 **87.72%**，与 API 资料页 `hit_accuracy` **87.72%** 完全一致；旧实现是全部成绩简单平均（76.61%），所以偏低。`accuracy_top100` 仍保留 Top100 的简单平均（86.20%）作参考。  
> 官方总分只取 **Top100（每图最佳）**；算 best200 会额外加权第 101–200 名，结果会高于官方，不可用来对总分。

排除了 **1,486** 条官网不计 pp 的成绩，主要原因是：

- `DA` 1,091 条；
- `RX` 13 条；
- 自定义速率 `DT/NC/HT`（1.1、1.25、2.0 等）；
- `Loved` 79 条、`Graveyard` 134 条、`Pending/None`；
- 无 online score 8 条。

界面右上角的 **“仅官方计分 / 包含全部成绩”** 切换两种口径；Top Plays 不再显示计分方法和逐条 Δ，改为：

| 列 | 含义 |
|---|---|
| **总 pp** | 该成绩的总 pp；本地用官方引擎重算，API 用官方 pp |
| **Aim / Speed / Reading** | 该成绩的 pp 分量 |
| **重算/官方差异提示** | 只有最大 \|Δ\| > 0.1 pp 时才在表头上方提示；否则不区分 |

排名和默认顺序仍然按总 pp。表头可排序（SR / Acc / 总 pp / Miss / 日期）；错误页提供“重试”。

![本地 lazer · 包含全部成绩](docs/screenshot-local-all.png)

```powershell
# 默认：仅官方计分
http://127.0.0.1:8000/?local=1

# 包含全部成绩
http://127.0.0.1:8000/?local=1&mode=all

# 指定 player
http://127.0.0.1:8000/?local=1&player=38970666&mode=official
```

> 本地模式没有官方账号总分：`career` 里的 Top100 加权和 + bonus 是本地估算，界面标“本地重算”。`顶部大号 pp` 与 `TOP100` 卡片都显示**含 bonus 的估算总分**，灰色小字写成 `加权和 + bonus X = 总分` 的格式。  
> `包含全部成绩` 会把不可计 pp 的成绩也纳入，数字只作参考。  
> `data/local_*.json` / `data/local_players/` 在 `.gitignore` 的 `data/` 下，不会提交。

## Top 200 tags / 月度 pp / 分布曲线

除特别说明外，所有「Top」统计（Mods 分布、tags、三维技能模型、分布曲线、Top 成绩表）统一使用 **Top 200**（每图最佳、按 pp 降序最多 200 条）。统计卡片右侧的等级/来源徽章已全部移除。

**Mods 分布** 独占一行，内部左右两栏，口径都是 Top 200（每图最佳）：

| 段 | 含义 |
|---|---|
| 组合统计 | mods 组合（**忽略 CL**）：`HDCL` 并入 `HD`，仅 `CL` 归入 `NM`，如 `HRAL` 30%、`HD` … |
| 单模组拆分 | 把组合拆开逐个计数，`HRAL` 记为 HR + AL；`NC` 并入 `DT(NC)`；**`CL` 不统计**；同一条成绩可计入多个模组，所以占比之和会超过 100% |

- 组合统计**忽略 CL**：`HD` 与 `HDCL` 合并显示为 `HD`，仅 `CL` 归入 `NM`；
- 拆分时 **DT 与 NC 合并**为 `DT(NC)`（两者都是 1.5× 速度 mod）；
- **单模组拆分不统计 `CL`**；`NM` 不产生模组，所以不出现在拆分里；
- 旧缓存里的 CL 组合也会在显示时合并（无需重新搜索）；数据字段：`mods_breakdown`。

![Mods 分布（忽略 CL）与 Top 200 tags（空 tags 计入分母）](docs/screenshot-qt-mods-tags.png)

API 模式读取缓存时也会立即应用最新 tags 缓存（例：mrekk 的 200 张 Top 图全部有 tag）：

![API mrekk Top 200 tags 200/200](docs/screenshot-qt-api-tags.png)

**Top 200 tags** 单独占一行，两种模式都会显示：

- 使用 **beatmap 页面显示的 related tags**，不是 `.osu` 里谱师填写的 `Tags`；
- 数据来自 API `GET /beatmapsets/{id}` 的 `related_tags`；
- 例如 Marble Soda 的标签是 `skillset/jumps / streams/flow aim / streams/bursts / skillset/alt`；
- **分母是全部 Top 200 谱面（空 tags 也计入分母）**；每张图每个 tag 最多计一次；
- 示例：3 张图，Tag 情况为 `{tag1}`、`{tag1, tag2}`、`{}`，则 `tag1 = 2/3 ≈ 66.7%`、`tag2 = 1/3 ≈ 33.3%`；
- 旧缓存也会按“含该 tag 的图数 / Top200 总图数”重新计算显示，无需重新搜索；
- **自动补全 tags**：API 分析读取 best 200 后，会对缓存中缺失的 beatmapset 自动调用 `GET /beatmapsets/{id}` 拉取 `related_tags`（没有 tag 的结果也会写入空列表缓存，避免反复请求）；本地导入也会对 Top 200 的 mapset 自动补全（需配置 API 凭据）。读取分析结果时还会按当前缓存重算 tags，旧缓存不用重新搜索即可生效；
- 首次遇到大量未缓存 mapset 时，补全阶段按 API 限制约 1 请求/秒进行（一个 API 玩家的 200 张图通常涉及 130–190 个 mapset，最坏约 3 分钟；进度条会显示「补全谱面标签 x/y」）；补全后缓存共享，之后再查同一玩家或缓存覆盖到的玩家无需重复请求；
- 根因是缓存只覆盖了 73 个 mapset，而 Top 200 往往涉及 130–190 个 mapset（Uzsoft API 缺 58 个）；补全后缓存共 **716** 个 mapset：Uzsoft API Top 200 有 **189/200** 张带 tag、本地 **184/200**；本机已缓存的其他 API 玩家读取时 **mrekk 200/200、Akolibed 200/200、4k110sh1 199/200**（Top 前端 jumps 90.5% / bursts 94.5% 等）；
- 标签缓存：`data/related_tags.json`（当前已补全），也可用 `python scripts/fetch_related_tags.py` 手动刷新；新版本启动时会把打包的种子缓存合并进现有缓存。

**月度 Top200 pp** 折线图（**仅本地模式**；API 成绩不再计算/显示月度统计）：

```text
对每个自然月：取截至当月月底的全部成绩
             → 按谱面去重（保留该图最高 pp）
             → 降序取前 200
             → Σ pp_i × 0.95^i
             → + bonus pp = 416.6667 × (1 − 0.995^N)
               （N = 该月去重谱面数，最多 1000）
```

- 是「截至当月的累计 Top200」，不是当月新增；
- **包含 bonus pp**（2026-12-27 起）：最后一个月与卡片「表现分」一致（Uzsoft 本地 official：加权 1,948.47 + bonus 380.02 = 2,328.49，卡片表现分 2,328.52/显示 2,329，差异来自 200 名之后和四舍五入的极小误差）；
- 数据字段：`monthly_pp[i]` = `{month, pp（含 bonus）, weighted_pp, bonus_pp, scores}`；旧缓存只在页面显示时按公式补 bonus，重新分析/导入后才有完整字段；
- 悬停显示该月 pp、加权和、bonus 与参与计算的有效谱面数；
- 实现：[app/analysis/monthly.py](app/analysis/monthly.py)。

星数分布和 PP 分布：**本地成绩**拆成左右两栏（左「全部成绩」、右「Top 200 成绩」）；**API 成绩只用 Top 200，显示为单栏**（不再显示「全部成绩」）；
- 两张图都是 24 bin 分布曲线，不再是柱子；
- 横轴 6 个刻度，覆盖实际范围；
- 纵轴是**占比 %**，不是条数；
- **橙色竖直虚线 = 中位数**，虚线底部标注数值；
- **粉色圆点 = 曲线峰值**，标注 `峰值 x · y%`（横坐标值 + 占比）；
- 鼠标悬停曲线时显示该位置的 `x（SR/pp） · y（占比%）`。

排名走势只在 API 模式显示；**本地成绩已删除该卡片**（本地没有 rank_history）。API 的排名走势横轴是日期，按从旧到新排列。PP/SR 分布两种模式都有，中位数虚线旁已标注数值；API 只展示 Top 200 单栏（桌面版与网页版一致）。

## 前端路由（可选浏览器版）

没有构建步骤，用 hash 路由区分页面：

```text
#/                         主界面（搜索框 + 分析本地成绩）
#/player?user=<name>       玩家分析面板
#/local?player=<id>&mode=  本地成绩面板（lazer + stable 合并，mode=official|all）
```

- 旧链接 ?user=mrekk / ?local=1&mode=all 会自动改写成上面的 hash；
- 浏览器前进/后退可用；
- 「可用」卡片才可点击，其余弹「开发中」提示。

## 模组筛选 pp

总 pp 左侧的 **「筛选模组」** 按钮（粉底黑字）可以按模组与平台筛选成绩并重算表现分（API / 本地两种面板都有）。筛选弹窗里每个模组简写后面都会显示对应的官方模组图标（`DT(NC)` 同时显示 DT 与 NC 两个图标；结果卡片的「含/不含」标签也会带上图标）。

![筛选模组弹窗](docs/screenshot-mod-filter.png)

规则：

- 每个模组有两个框：**✓ 只统计包含**该模组、**✗ 只统计不包含**该模组；两个都不选表示可以包含也可以不包含；同一模组的 ✓ 与 ✗ 互斥；
- 例：**✓HR + ✗DT(NC)** → 统计所有含 HR 且不含 DT/NC 的成绩（HRHD、HRFL 等都算）；
- **全部不选 = 全部成绩**；
- `DT` 与 `NC` 合并在 `DT(NC)` 一个桶（✓ = 含 DT 或 NC，✗ = 两者都不含）；`CL` 是单独模组（不再默认包含/忽略）；
- 弹窗底部只有 **清空** 和 **筛选** 两个按钮；
- 点击 **筛选** 后弹出平台选择：**仅 stable / 仅 lazer / 全部**（按钮上带当前成绩池的平台数量，没有成绩的平台自动禁用）。

```text
从「全部已计分成绩」里按上述规则筛选（本地用完整存档，API 用 best 200）
→ 每张谱面只取最高 pp 的一条
→ 按 pp 降序，全部命中谱面参与 Σ pp_i × 0.95^i（最多 1000 条）
→ + bonus pp = 416.6667 × (1 - 0.995^N)，N = 命中唯一谱面数（上限 1000）
```

- 结果卡片：**筛选后表现分**（`加权和 + bonus = 总分`）、加权和、匹配成绩、唯一谱面，前 200 条成绩表（带平台列）；条件标签「含 HR」「不含 DT(NC)」后同样带模组图标；
- API 侧「无任何模组条件 + 平台 = 全部」时结果直接等于官方 pp（bonus 按官方总分反推）；其它情况 bonus 按命中谱面数估算；
- 本地模式基于完整存档计算；API 模式基于 best 200（旧缓存只有 Top100 时会提示刷新）。

![选择平台](docs/screenshot-platform.png)

![筛选结果](docs/screenshot-mod-result.png)

实测（2026-12-26）：

| 数据源 | 条件 | 平台 | 表现分 | 加权和 | bonus | 匹配 |
|---|---|---|---:|---:|---:|---:|
| 本地 all | 无 | 全部 | 3,547 | 3,133 | 414 (N=1000) | 3,220 |
| 本地 all | ✓HR ✗DT(NC) | 全部 | 2,120 | 1,765 | 355 (N=381) | 775 |
| 本地 all | 无 | 仅 stable | 5 | 3 | 2 (N=1) | 1 |
| API mrekk（best 200） | 无 | 全部 | 32,442（=官方） | 32,028 | 415（反推） | 200 |
| API mrekk | 无 | 仅 stable | 31,921 | 31,678 | 243 (N=175) | 175 |
| API mrekk | 无 | 仅 lazer | 20,194 | 20,144 | 49 (N=25) | 25 |

接口：

```text
GET /api/v1/players/{user}/mod-filter?include=HR&exclude=DT(NC)&platform=all|stable|lazer
GET /api/v1/local/mod-filter?player=<id>&mode=official|all&include=HR&exclude=DT&platform=all
```

本地成绩索引由导入脚本生成：`data/local_players/<id>/plays_official.json`、`plays_all.json`。

模组图标：来自 osu! wiki（`osu.ppy.sh/wiki/images/.../mods/<ACR>.png`，59 个标准/ lazer 模组，共约 97 KB），下载到 `web/icons/mods/<ACR>.png` 由应用离线提供（`/static/icons/mods/...`）；不依赖外网加载。
## 总分 pp 公式（官方口径）

官方总分**不是**「Top100 加权 + 按游玩次数算 bonus」。`ppy/osu-queue-score-statistics` 的
`UserTotalPerformanceAggregateHelper` 实际逻辑：

1. 取出该玩家 `pp IS NOT NULL AND preserve = 1 AND ranked = 1` 的成绩，按 pp 降序 **LIMIT 1000**；
2. 按 `beatmap_id` 分组，每张图只保留最高 pp（`preserve` 本身只保留每图 user high，基本一一对应）；
3. 全部去重成绩参与 `Σ pp_i × 0.95^i` —— **没有 100 条截断**；
4. `+ 416.6667 × (1 − 0.995^N)`，N = 第 1 步取到的成绩数（≤1000）。

旧实现的两个错误（已修正）：

- bonus 用 `0.9994^playcount`：衰减系数错（应为 0.995），N 也错（应为去重成绩数，不是游玩次数）；
- 加权只算前 100 条：101–1000 的尾巴在 pp 高的账号上值 1–13 pp。

修正后实测（Uzsoft，2026-12-11）：

| 数据源 | 加权和 | bonus | 总分 | 官方 pp | 差 |
|---|---:|---:|---:|---:|---:|
| API（官方 best 200） | 1,948 | 396（反推，N≈601） | 2,345 | 2,344.67 | 0 |
| 本地 official（477 图 / 1,302 条） | 1,946 | 379（N=477） | 2,324 | 2,344.67 | −20.5 |

本地剩下的 −20.5 pp 全部来自成绩不完整（本地 477 张图 vs 账号实际 ≈601 张图），不是公式问题。

> API 模式拿不到 N（官方只给 best 200），所以用「官方总分 − 加权和」反推 bonus，界面上标注「按官方总分反推」；
> 本地模式用本地区重谱面数直接代入公式。

## 刷新按钮

玩家昵称右侧有一个 **↻** 按钮，用于重算当前玩家的全部指标：

| 模式 | 行为 |
|---|---|
| API / 演示 | 重新走 `analyze?refresh=true`：重拉 top100、重算 pp 分量与所有面板 |
| 本地成绩 | `POST /api/v1/local/{player}/recompute`：后台重跑 `import_all_players.py --offline --player <id>`（lazer + stable 合并），完成后自动重新加载 |

- 重算期间按钮旋转并禁用；
- 本地重算本机约 **25–30 秒**（3,000 条成绩走官方引擎）；
- 失败会自动重试一次，并在错误里写明是哪个 player、哪一步失败；
- 本地重算只会更新该 player，其他 player 的索引条目保持不变。

### 重算失败怎么排查

**最常见：lazer 更新后报 `FAILED: ... no players found`（`--list-players` 显示 `local scores: 0`）**。

- 原因：lazer 升级（如 2026-12-24 升到 `2026.1223.1.0`）会改 Realm schema；bridge 编译的 `ppy.osu.Game` 版本较旧时，打开 `client.realm` 副本会触发迁移并变成 0 条成绩（原始 `client.realm` 不受影响，因为先复制再读）。
- 处理：把 [tools/osu-pp-bridge/osu-pp-bridge.csproj](tools/osu-pp-bridge/osu-pp-bridge.csproj) 里两个 `ppy.osu.Game*` 包升到 NuGet 最新（当前 `2026.1204.0`），执行 `dotnet build tools/osu-pp-bridge`，再点刷新或跑 `python scripts/import_all_players.py --offline`。
- 现在脚本会直接提示：`client.realm returned 0 scores. The installed lazer Realm schema is likely newer than the ppy.osu.Game version ...`。
- 2026-12-25 修复后实测：Realm 读到 3,349 条（Uzsoft 3,326），本地 official 1,318 条，与 API best 200 逐条对账 **max |Δ| = 0.0115 pp**（200/200 匹配）。

**桌面版本地分析显示 `exit 1` / 本地重算失败（v0.2.1 增强诊断）**：

- 失败详情现在会直接显示在错误页，并写入 `%LOCALAPPDATA%\osu-insight\logs\local_import.log`；
- 同时检查 `logs/cli_error.log`、`logs/app.log`，请把这三个日志中最近一次的内容发给维护者；
- 常见原因是 **osu!lazer 正在运行、`client.realm` 被占用**：退出 osu!lazer 后重试；复制 Realm 失败时新版会直接提示；
- Realm 读取为 0 条时会明确提示 `client.realm returned 0 scores`，通常是 lazer Realm schema 比 bridge 编译的 `ppy.osu.Game` 新，需要更新 bridge 包；
- 另有本地 `scores.db` 异常、磁盘空间不足、子进程被安全软件拦截等可能，日志会给出具体阶段。

**API Top 200 部分行缺少三维分量 / SR 像无 mod（v0.2.1 修复）**：

- 根因通常是首次分析时部分 `.osu` 谱面下载失败或官方 bridge 单条计算失败；此时旧的 API 属性跳过逻辑会让 SR 退回无 mod 的 beatmap 基础值；
- 新版对谱面下载增加 **429/5xx/网络错误重试**，并优先使用本地 stable/lazer 谱面索引；
- bridge 没算出的行会自动补取 osu! API 的 mods 难度属性，至少保证 SR 和难度形状是开 mod 后的值；
- 如果三维 pp 分量仍为空，说明对应谱面文件无法取得/官方引擎无法计算该条成绩；点刷新重试，并查看 `%LOCALAPPDATA%\osu-insight\logs\app.log` 中 `unresolved beatmaps` / `bridge pp errors` 行。

**报 `FOREIGN KEY constraint failed`（2026-12-27 修复）**：

- 原因：`jobs.user_id` 外键指向 `users(id)`（`users` 表只存 osu! API 玩家资料）。本地 `recompute_local` 任务曾把本地玩家 id 写进 `user_id`；如果这个数据库从未做过 API 分析（`users` 为空，例如本地专用/首次数据目录），插入任务直接触发外键错误。
- 修复：本地任务（单个玩家重算 / 全部导入）的 `jobs.user_id` 一律为 **NULL**（玩家 id 只作为任务参数传给导入进程）；API 分析任务不受影响。无需迁移旧数据库。
- 回归测试：`tests/test_local_jobs.py`（空 `users` 表下新建本地任务 + 走 LocalApi 启动导入）；旧版本可直接复现 `sqlite3.IntegrityError: FOREIGN KEY constraint failed`。

`import_lazer.py` 里调用官方引擎（bridge）时，如果子进程**没有返回被捕获的 stdout**，现在会：

1. 抛出明确错误：`bridge produced no output (rc=..., stderr=...)`；
2. 把完整命令与返回码写进 `data/import_lazer_error.log`；
3. 任一步失败都会带出 `FAILED: <player> exit N: <stderr 尾部>`。

常见原因：服务进程是**无控制台的 `pythonw` 或已关闭的终端**启动的（子进程 stdio 不可用），
或 bridge 没构建（`dotnet build tools/osu-pp-bridge`）。

> 启动服务请用有控制台的方式：
>
> ```powershell
> .\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
> ```
>
> 不要用 `pythonw.exe`，也不要在终端关闭后继续用旧进程点「刷新」。

## Top 200 成绩表

![Top 200 成绩表（桌面版新增 Acc pp / IF FC 总 pp 列）](docs/screenshot-qt-top200.png)

「Top 200 成绩」表展示 **最多 200 条每图最佳成绩**（按 pp 降序）：

- API 模式：正好是能拿到的全部 best 200（不含 recent，见「采集」与「没有全量历史」）；
- 本地模式：本地区重后按 pp 降序的前 200 张图（Uzsoft：485 张图 → 显示 200 行）；
- 星数/PP 分布右侧的「Top 200 成绩」也同步改成 200 条；
- Mods 分布、Top 200 tags、`accuracy_top200`、三维技能模型、月度 pp 也统一为 **Top 200**；API 模式不再计算/显示月度 pp；
- **Acc pp**：官方引擎给出的该成绩 Accuracy pp 分量（`pp_accuracy`）；
- **SR**：列宽 72px，按官方星数光谱（`0.1 #aaaaaa→#4290fb`, `1.25 #4fc0ff`, `2.0 #4fffd5`, `2.5 #7cff4f`, `3.3 #f6f05c`, `4.2 #ff8068`, `4.9 #ff4e6f`, `5.8 #c645b8`, `6.7 #6563de`, `7.7 #18158e`, `9.0 #000000`, `10.0 #000000`）绘制圆角实心气泡；文字按官方 `ForStarDifficultyText`：<6.5★ 黑色 75% 不透明度、6.5–<9★ `#ffd966`、≥9★ 文字渐变（`#f6f05c → #ff8068(9.9) → #ff4e6f(10.6) → #c645b8(11.5) → #6563de(12.4)`）；6★ 左右紫底黑字、9★ 黑底黄字；
- 每行高度 80px，谱面标题/艺术家与难度自动换行，完整显示；
- Combo 列宽 80 → 96px（其他列小幅收紧补偿），可完整显示 `xxxx/xxxx` 与 `1,013/1,013`；
- **IF FC 总 pp**：保持当前准确率不变、把 miss 置 0 并补满连击（`max_combo` 取谱面最大连击）后，用同一套官方引擎重算出的总 pp（`pp_fc`）；已经是 miss=0 的成绩此列等于当前总 pp；
- **Miss 列**：miss > 0 时数字红色加粗，miss = 0 时使用普通文字颜色（深色主题下为白色）；
- 这两列来自 2026-12-27 重新构建的 bridge（`pp_accuracy` / `pp_fc`）；旧缓存分析在重新分析前这两列显示 `—`；
- 同一张图的多次尝试不再共用 `attributes` 里的 pp 分量：现在 `pp_aim/pp_speed/pp_reading/pp_accuracy/pp_fc` 都存在每条成绩自身（此前按 `(beatmap, mods)` 共享会导致 IF FC / Acc pp 串到同一图另一条成绩，出现 FC 反而低于当前 pp 等异常）；
- 表格下方有公式注脚；`QTableWidgetItem` 的前景色不再被全局 QSS 覆盖，pp 粉色、Acc 绿/黄、Miss 红均正常显示；
- 筛选结果表仍为 9 列，只有 Top 200 主表新增这两列。

**平台列（stable / lazer）的判定**：

- 本地：lazer 记录来自 `client.realm`，stable 记录来自 `scores.db`，直接标记；
- API：v2 的每条成绩 `type` 都是 `solo_score`，不能靠它区分。正确信号是 **`legacy_score_id`**：
  - `legacy_score_id != null` → 成绩源自 stable/legacy → `stable`；
  - `legacy_score_id == null` → lazer 原生 → `lazer`。
  - 实测 mrekk best 200：**175 条** `legacy_score_id` 非空（mods 都带 `CL`）、**25 条**为空；旧 heuristic（`type == "solo_score"`）会把 200 条全判成 lazer，已修正。
- 关于「含 CL 就算 stable」：现有数据里 `legacy_score_id != null` 与「mods 含 CL」**完全等价**（mrekk 175=175、WhiteCat 57=57、Uzsoft 0=0），CL 可以作为兜底；但 lazer 玩家也能手动选 Classic 模组，这种成绩 `legacy_score_id` 为空却带 CL，用 CL 会被误判成 stable。因此优先用 `legacy_score_id`，仅在字段缺失时才回退 CL。

**表现分 & 准确率**：

- 表现分（API / 本地同一格式）：`表现分 = 每图最佳加权和 + bonus`；本地卡片显示 `1,949 + bonus 380（N=485） = 2,329`，API 显示 `32,028 + bonus 415（N≈1,074，按官方总分反推） = 32,442`；
- 准确率：本地按官方总准确率口径（每图最佳 0.95^i 加权平均），API 用资料页 `hit_accuracy`；两者实测一致（Uzsoft 均 87.72%）；
- 统计卡片的标题文字为白色；卡片右侧的等级/来源徽章（A 级、Top100 pp、本地/API 等）已全部移除。

## 本地 Top 成绩为什么会缺条目

本地 Top 列表本身是「本地区重成绩的真实 Top N」——已核对：等于 `plays_*.json` 按 pp 排序、每图去重后的前 N 条。之前觉得缺失，具体原因如下（前三项已修复）：

![包含全部成绩 Top 200：Stark Raving Mad 173.52 已恢复](docs/screenshot-local-all-top.png)

1. **显示上限**：旧代码固定只显示前 100 条；现已改成 Top 200。
2. **导入默认 `--limit 3000` 截断（已修复）**：Realm 3,265 条 → 候选 3,162 条，旧默认只取排序前 3,000，丢 162 条（全是 DA/CL 等不计 pp 成绩，只影响「包含全部成绩」）。`--limit` 默认改为 `0`（全部），all 模式可计算成绩 2,924 → 3,087。
3. **谱面文件解析的两个 bug（已修复）**：
   - `import_lazer.resolve_map()` 在 `--offline` 时**没有检查 `data/lazer_maps/` 下载缓存** → 缓存里已有的 15 张图 / 22 条成绩被误判「缺图」跳过；**Stark Raving Mad（beatmap 166350，173.52 pp）就在其中**；
   - 另有 48 张图从未下载（51 条成绩）；已全部从 `osu.ppy.sh/osu/{id}` 下载到 `data/lazer_maps/`。
   - 修复后：3,164 条候选全部算出 pp（all 3,087 → **3,164**；official 1,313 → **1,315**）。「包含全部成绩」Top 榜恢复 178.21（New World）、**173.52（Stark Raving Mad）**、173.03（Mischievous of Alice）等成绩。
4. **DA 等不计 pp 的成绩只在「包含全部成绩」里**：Stark Raving Mad 是 `DA(AR10)+AL`，官方不计 pp，所以「仅官方计分」不会显示它；切到「包含全部成绩」即可看到（当前 #2）。
5. **Realm 只有本机 lazer 成绩**：账号 22,256 次游玩 vs Realm 3,265 条；但修复缺图后，官方 best 200 已 **200/200** 全部能在本地找到（之前缺的 Quaerite Veritatis 90.02 也是缺图，不是 stable 成绩）。其它本地 player（mrekk 8 条、Uhvdos 1 条等）只是 Realm 里的零星记录，不是完整成绩，切过去 Top 表自然几乎为空。

修复后 Uzsoft 本地：official 1,318 条 / 485 图，总分 **2,329**；all 3,219 条 / 1,112 图，总分 **3,547**。
## 三维技能模型（Aim / Speed / Reading）

当前主视图的雷达只使用三个**纯**官方 pp 分量；Accuracy pp 与 bonus 单独列出、不进入三元图：

```text
对 Top 200 每图最佳成绩：
  w_i = 0.95^i
  aim_pp     = Σ w_i · pp_aim_i
  speed_pp   = Σ w_i · pp_speed_i
  reading_pp = Σ w_i · pp_reading_i
  acc_pp     = Σ w_i · pp_accuracy_i          # ACC PP 行（不参与雷达）
  bonus_pp   = 416.6667 × (1 − 0.995^N)       # BONUS 行（不参与雷达）

share_axis = axis_pp / (aim_pp + speed_pp + reading_pp)

官方总 pp（每个成绩独立计算）：
  pp_i = Norm(1.1, Aim_i, Speed_i, Accuracy_i, Reading_i) × 1.12 + (账号 bonus 在聚合后单加)
```

- `pp_aim / pp_speed / pp_reading / pp_accuracy / pp_fc` 都来自官方 C# 引擎（bridge 2026-12-27 版新增 `pp_fc`）；
- 图例 / 雷达图只含 `AIM / SPEED / READING`，三元图百分比由这三项原始分量占比决定；
- `ACC PP` 与 `BONUS` 是三条轴下面的两行，独立显示、不进三元图；ACC 用官方 `pp_accuracy` 的加权和，BONUS 用账号 bonus；
- **为什么这些单项不等于总 pp**：官方总 pp 对 Aim / Speed / Accuracy / Reading 做 **1.1 范数聚合后再 ×1.12**（见 `OsuPerformanceCalculator`：`Total = Norm(1.1, aim, speed, accuracy, reading) * 1.12`），不是简单相加；面板说明里已写明这条公式，避免误解。旧缓存分析在显示时把旧的归一化值还原为 `raw_pp`，并用加权总 pp 反推缺失的 ACC 分量；
- 三元图三个顶点分别是 Aim / Speed / Reading；
- 等边三角形的中心是 33.3 / 33.3 / 33.3；
- 点相对中心的偏移（百分点）表示倾向；
- 旧的 Precision / Stamina / Tech 六维模型先搁置，不再显示在主视图。

Uzsoft 本机 local official（2026-12-27 重新导入后）：

```text
Aim 78.1% / Speed 16.4% / Reading 5.5%  → 偏向 AIM
雷达三项：AIM 1,325.11 + SPEED 279.02 + READING 92.45 = 1,696.58 pp
ACC PP 行：165.14 pp（官方 Accuracy 分量 0.95^i 加权和）
BONUS 行：380.02 pp（N=485 张去重谱面）
（总 pp 另有官方 Norm(1.1, …)×1.12 聚合，最终表现分 2,328.52 / 显示 2,329）
```

API 分析时不再依赖 `api_reconcile_<id>.json`：jobs 会自动调用官方 bridge 为 Top100 计算 `pp_aim / pp_speed / pp_reading`，再生成同一张三元图。首次分析如果缺少谱面会**并发下载**（默认 6 路，可用 `OSU_INSIGHT_MAP_WORKERS` 调整），之后走缓存；`api_reconcile` 报告仍保留，用于可选的逐条 Δ 对账。

本机实测（WhiteCat / Rafis 首次分析）：

| 方式 | 每张缺失谱面耗时 |
|---|---|
| 串行下载 | ~3.1 s |
| 6 路并发 | **~0.52 s**（约 6×） |
| 12 路并发 | ~0.52 s（无进一步收益，6 路已到瓶颈） |

## API 真实账号对账

把 OAuth 应用凭据放进 `.env`：

```dotenv
OSU_CLIENT_ID=你的_client_id
OSU_CLIENT_SECRET=你的_client_secret
```

```powershell
# 拉取 API top100 → 离线图库 → 官方引擎 → 对比 API pp
python scripts/reconcile_api.py --player Uzsoft --limit 100 --offline
```

输出 `data/api_reconcile_<user_id>.json`，并可通过 `GET /api/v1/reconcile/<user>` 读取。脚本会给出：

- matched / within 0.1 pp / median |Δ| / max |Δ|；
- 每条成绩的 `api_pp`、`engine_pp`、`delta`、mods、accuracy、combo；
- legacy score 会自动加 `ModClassic` 并按 legacy 路径重算。

本机 live 结果（Uzsoft, 2026-11-14）：

| 指标 | 结果 |
|---|---|
| matched | **100 / 100** |
| within 0.1 pp | **100** |
| median \|Δ\| | **0.00** |
| max \|Δ\| | **0.01** |

> 官方总分 = 加权和 + bonus，公式来自 `osu-queue-score-statistics`：`416.6667 × (1 - 0.995^N)`，N 是「去重后的每图最佳成绩数」（服务端查询上限 1000）。API 模式下 N 无法直接获取，应用用「官方 pp − 加权和」反推 bonus。

应用 API 模式会自动读取报告，用于 **Aim / Speed / Reading 分量**；重算 pp 与官方 pp 没有明显差异时不再显示 Δ 面板，只有差异超过阈值才在 Top 200 表头上方提示：

![API 模式（Uzsoft）：下载的玩家头像、Top 200 数据与分布](docs/screenshot-qt-api.png)

![API 排名走势：按日期从旧到新](docs/screenshot-qt-api-trend.png)

没有 OAuth 凭据时，可用公开成绩 fixture 验证链路（本机结果 **2/2，0.00 pp**）：

```powershell
python scripts/reconcile_api.py --scores-json tests/fixtures/api_scores.json --offline
```

## 重要限制

- **API 配额**：官方要求 ≤60 请求/分钟，且不要对同一用户/谱面高于每分钟 1 次。本项目用全局 1 req/s + 缓存遵守。
- **没有全量历史**：API 单人上限实测为 `best` 200 条、`recent` 100 条（offset 再深返回空），没有「列出全部成绩」的接口。应用只取 best 200（全部可得的最好成绩），不混入 recent。完整成绩只能来自本地存档（自己的账号）；历史 pp 曲线需要自己定期快照（`user_snapshots` 已建表）。
- **没有排行榜 API**：`/rankings/*` 只有 kudosu；同分段百分位只能靠 data.ppy.sh 离线算。
- **算法版本**：2026-07-03 官方 pp/SR 大改，rosu-pp 4.0.x 仍停在 2025-10 算法。所以**绝对 pp/SR 只信 API**，本地只做相对估算（Phase 2 的 FC 缺口会据此标注置信度）。
- **data.ppy.sh 许可**：仅限统计分析与测试；公开部署前必须先联系 `contact@ppy.sh`。

## Roadmap

- [x] Phase 0：OAuth 链路、API 客户端、限流
- [x] Phase 1：SQLite 缓存、Top 100 采集、三维 pp 三元图、Top Plays、演示模式
- [x] 官方 C# 引擎 POC：`ppy.osu.Game 2026.1204.0`，公开成绩对账 0.00 pp
- [x] 本地 lazer 接入：Realm → 官方引擎 → Top Plays 列
- [x] 主界面：功能卡片入口 + hash 路由（其余功能占位）
- [ ] Phase 2：快照趋势、稳定性、FC 缺口、近况/潜力 pp、双人对比
- [ ] Phase 3：图池推荐、人群百分位、Docker
- [ ] Phase 4：本地 osu! DB / replay、多 ruleset

## 许可证

- osu-insight 自身代码：**MIT License**，见 [LICENSE](LICENSE)；
- 完整第三方清单与文本：[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)、[licenses/](licenses/)；
- 特别提示：pp bridge 包含 `ppy.osu.Game.Resources`、osu! wiki 的 Mod 图标均为 CC BY-NC 4.0（非商业）；PySide6/Qt 使用 LGPL-3.0 选项；Qt 第三方归属与源码提供声明见 `licenses/QT-NOTICE.md` / `QT-THIRD-PARTY.*`；
- 联系方式：**18657108780@163.com**。

## 参考

- [osu! API v2 文档](https://osu.ppy.sh/docs/)
- [2026-07-03 pp/SR 更新](https://osu.ppy.sh/home/news/2026-07-03-performance-points-star-rating-updates)
- [rosu-pp](https://github.com/MaxOhn/rosu-pp) / [rosu-pp-py](https://pypi.org/project/rosu-pp-py/)
- [data.ppy.sh](https://data.ppy.sh/)

与 osu! / ppy Pty Ltd 无隶属关系。
