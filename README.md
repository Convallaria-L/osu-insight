# osu-insight

osu-insight 是一个 osu! 标准模式成绩分析工具。可以查询在线玩家，也可以导入本机的 lazer 和 stable 成绩，查看每张谱面的最佳成绩、pp 分量和技能分布。

![演示玩家的成绩概览](docs/interaction-overview.png)

## 第一次使用

Windows x64 用户请完整解压压缩包，双击 `osu-insight.exe`。保留旁边的 `_internal` 文件夹。默认打开 Qt 桌面窗口，无需另装 Python、.NET 或浏览器。升级时把新版完整解压到新目录。程序会读取原来的个人设置和分析缓存。

| 想做什么 | 从哪里开始 |
|---|---|
| 先看效果 | 点 **查看演示**。使用 8 张谱面的元数据和 32 条合成成绩，无需账号。 |
| 分析自己的存档 | 点 **分析本地成绩**。首次扫描会从 lazer 的 `client.realm` 识别玩家，再合并同名玩家的 stable 成绩。只装 stable 时无法单独建库。 |
| 查询在线玩家 | 输入用户名、`@用户名`、数字 ID 或 osu! 玩家主页链接，按 Enter。首次搜索可选 **绑定并继续**，凭据验证成功后会接着搜索。 |

![首页的三种入口](docs/interaction-home.png)

### 等待期间也能查看成绩

在线查询拿到玩家资料后就显示主页头图。最佳成绩每次最多读 100 条，先到的成绩可以立即搜索。**Ctrl+F** 可以按歌名、曲师、难度、ID 或平台查找；搜索框不检索 Mods。正式结果打开时会带上搜索词，并尽量定位到同一张谱面。

- **实时预览**分批更新技能构成。在线分析按 pp 从高到低，先计算前 20 条，再扩到 75 条，最后处理余下成绩。右上角显示已计算的条数和已载入的条数。分量与标签会随进度变化。
- **上次结果**来自本机缓存。资料更新和谱面下载在后台继续。只有完整报告才会写入分析历史。
- **lazer 原始记录**先显示歌名、准确率和 Mods。本地未保存 pp 时，名次和 pp 暂时显示「—」。重算中会分批补入 pp 和三项技能，进度栏显示已处理的成绩条数。最终报告会合并同名玩家的 stable 成绩并使用官方引擎重算。
- **本地导入**一次读取各账号的成绩，只从 lazer 曲库取出这次分析缺少的谱面。新打的谱面也能增量补齐。手动导出整套离线图库仍可用。
- 首次访问有短暂淡入。系统开启减少动态效果后，支持该偏好的环境会跳过动画。

![分批加载中的演示成绩](docs/interaction-live.png)

### 常用操作

- **返回主页** 或 `Ctrl+K` 聚焦搜索框。分析进行中可点 **后台运行**，从首页查看进度或结果。后台任务只在当前会话内跟踪，完成时不会打断其他操作。
- 首页的 **继续查看** 保留上份结果的阅读位置、排序、关键词和筛选。玩家、计分范围或分析结果变化后，按新数据重新开始。
- 结果页按 `Ctrl+F` 跳到 **Top 200**。可以组合多个关键词搜索谱面、曲师、难度、ID 或平台（不检索 Mods）。点击可排序的列名切换升降序，`#` 始终表示原排名。表格有足够空间时默认显示 [完整的 16 列](#top-200-成绩表)。窄窗口可点 **全部列**。每次重新打开玩家时优先读取本机缓存；只有点 **刷新** 才会重新计算当前玩家或重新通过 API 下载成绩。
- 用 **Top 200 成绩** 卡片标题右侧的 **筛选成绩** 在一个窗口选择平台、必含与排除模组。**重置** 只清空当前草稿，**应用筛选** 后才会重算。`Esc` 取消编辑，结果卡上的 **清除** 移除已应用条件。筛选结果与完整 Top 200 分开显示。
- 本地玩家下拉菜单可以切换玩家或 **重新扫描所有玩家**。**仅官方计分** 和 **包含全部成绩** 使用各自的分析结果。平时点 **刷新** 只重算当前玩家。

## 玩家主页与技能对比

主页保留本人的总 pp、排名、准确率、走势和技能构成。在线成绩的游玩次数与最高单曲 pp 紧跟在准确率右侧；本地成绩左侧依次为准确率、游玩次数（当前计分范围内参与统计的成绩数）和最高单曲 pp。在线头像和封面加载失败时使用自带图案。本地成绩优先展示月度 Top 200 pp，缺少历史数据时显示最佳成绩的 pp 分布。点击代表成绩可跳转到表格中的原始记录；星数使用与 Top 200 相同的官方星等气泡，右侧显示该成绩的评分徽章。API 分析时点击玩家头像或用户名可在浏览器中打开其 osu! 主页。

**技能构成**始终画当前玩家。把瞄准、速度和读图的加权 pp 分别除以三项之和，得到各自的占比。准确率分量和奖励 pp 单列。占比更高说明该项在自身构成中占得更多，比较实际分量可选「加权 pp」。

### 同水平

**技能对比**默认展示同水平玩家的分布。优先取全球排名前后各 50 名，排除本人。例如全球第 180 名对应第 130 至 230 名。全球前 50 名使用第 1 至 101 名，排除本人后仍有 100 个位置。每人和每个名次最多计入一次。找不到的名次保留空缺。

- 柱高表示落在该区间的人数。三项共用横轴范围。悬停查看区间和人数，网页版也可聚焦图形后按左右方向键。
- 圆点标出本人，竖线标出样本中位数，色带覆盖第 25 至第 75 百分位。四分位数按每人一个值做线性插值。
- 「高于人数」按当前单位统计严格低于本人显示值的样本人数，持平不计。例如 83 / 100 表示本人的这一项高于 100 位参考玩家中的 83 位。只适用于当前样本。
- 本人的数值大于中位数时显示为红色，小于时显示为绿色，相等时显示为黄色；中位数本身保持中性色。
- 参考玩家须与本人计分范围和算法代次一致，至少有 20 条成绩可计算三项分量，覆盖率不低于可用最佳成绩的 80%。不足 3 人时不绘制分布，少于 10 人会提示样本较少。
- 「样本详情」列出名次、三项数值、总 pp、覆盖条数、来源和日期。点名字可以直接和该玩家比较。演示中的排名、成绩和 100 位参考玩家为合成示例，与真实分析隔离。

### 获取数据

打开对比时先读本机分析和缓存。没有样本时会注明「尚未联网查找」。点 **联网查找同水平玩家** 或 **联网补充样本** 才会访问公开榜单并计算对比。此操作需要绑定 osu! API，可能下载较多缺失的 `.osu` 谱面文件。可随时停止，下次复用已完成的玩家。

- 官方[排行榜接口](https://osu.ppy.sh/docs/index.html#get-ranking)有[翻页上限](https://github.com/ppy/osu-web/blob/master/app/Http/Controllers/RankingController.php)。全球排名超过 10,000 时，先用地区榜定位候选人。若样本不足且其他榜单可查，会再尝试至多两个地区。只接受接口返回的全球名次，地区名次和 pp 都不会当作全球名次。
- 查不到完整的前后 50 名时，全球 10,000 名外的官方口径分析允许在当前全球名次的 **±1%** 内按距离取最近的最多 100 位候选。扩大时标注「相近排名」，显示实际名次区间、地区和前后 50 名内的人数。样本可能偏向同一地区，也可能不足 100 人。
- 候选人还要通过成绩数量和覆盖率检查。首次计算且双方分量齐全时，先显示本人和 3 位参考玩家各自前 20 张谱面的速览。之后按每人最多 200 条最佳成绩计算。速览不写入完整样本缓存。
- 每个参考玩家只保存对比用的摘要，不替换主页分析。补充时会复用 24 小时内、玩家 ID 和全球名次均匹配的有效摘要。已有数据来自不同时间，名单中可核对日期。
- 本地「仅官方计分」缺少全球排名时，可以用已有同账号资料或点 **查询排名并比较** 联网按 ID 匹配。个人技能仍按本地成绩计算。「包含全部成绩」只和采用相同范围的本地分析比较。没有全球排名时仍可用指定玩家。

### 指定玩家

在技能对比卡片切到 **指定玩家**，选择已分析的玩家，或输入用户名、`@用户名`、ID、osu! 玩家主页链接。先查缓存，未命中时可点 **联网查询**。对方不受全球名次范围限制。彩条是本人，灰条是对方。差值为本人减去对方，单位分别是 pp 和百分点。双方数值较高的一方显示为红色，较低的一方显示为绿色，相等为黄色；差值大于 0 为红色，小于 0 为绿色，等于 0 为黄色。按 `Esc` 返回同水平分布。

![指定玩家的三项技能差异](docs/comparison-player.png)

## 快速开始（源码）

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev,desktop]"

# 原生桌面窗口（默认：不打开浏览器、不启动 HTTP 服务、不占端口）
.\.venv\Scripts\python.exe run_app.py

# 可选：浏览器版（FastAPI + http://127.0.0.1:8000，供调试/回退）
.\.venv\Scripts\python.exe run_app.py --web
```

### 本地设置与数据

- 桌面版默认检查 `%APPDATA%\osu\client.realm` 和 `%LOCALAPPDATA%\osu!\scores.db`。非默认安装可在 **设置 → 本地成绩 → 选择目录** 指向包含相应文件的文件夹，也可以恢复默认。环境变量 `OSU_LAZER_DIR` 和 `OSU_STABLE_DIR` 优先于界面设置。
- 目录改变后，下次本地分析重新识别玩家。数据库没有更新时直接读取缓存。缺失的谱面可能需要联网下载。本地分析和演示无需 API 凭据。发布包不含玩家数据库、凭据或 `.osu` 谱面文件。
- Windows 版默认在 `%LOCALAPPDATA%\osu-insight` 保存设置、缓存和日志。可在启动前指定 `OSU_INSIGHT_HOME` 使用独立目录。不要分享 `settings.json`、`.env` 或个人数据库。
- 桌面版通过 `app/local_api.py` 进程内调用分析服务，无需启动 HTTP 服务。运行 `osu-insight.exe --web` 可选用本机浏览器前端。两端共享 `app/services.py` 和 `app/jobs.py`。
- `osu-insight.exe --qt-selftest <目录>` 在临时数据库里跑演示分析和模组筛选，输出首页、设置、概览、同水平分布、指定玩家、Top 200、模组与标签、加载预览、筛选窗口和结果截图。已有本地数据时还会输出本地页，请留意截图中的路径和玩家信息。

### 构建 Windows 程序

从源码打包需要 .NET 10 SDK 和上面创建的 Python 虚拟环境。官方 pp 引擎也可单独构建，参见下文。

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
- 首次分析全新玩家仍需联网下载缺失谱面/补全 tags，受 osu! API 限速影响；已缓存数据在本机复用，普通搜索/打开玩家不会重新计算或下载成绩，只有手动 **刷新** 才会重算；本地 lazer 用户会优先导出自有谱面，不需要重新下载这些图；
- 发布压缩包会附带 `dist/osu-insight-win64.zip.sha256` 校验值；`--qt-selftest` 可用于验证打包后 Qt 能离屏渲染。

### 外观与语言

所有悬停提示即时出现，显示在光标右上并跟随光标移动，框的大小随内容变化而边框与文字间距保持一致；内容与控件文字完全相同时不再显示提示。提示文字不再自动折行，只在 Mods 分布的不同 Mod/百分比之间、Top 200 标签与含义/百分比之间换行。Top 200 表头、谱面名称、代表成绩的谱面名称、总 pp/各分量数字和 **精简列/全部列** 切换按钮不显示悬停框；代表成绩的 Mod 图标仍可查看明细。Mods 分布与 Top 200 标签行悬停时高亮，点击/长按不会多出额外效果，网页版也同样采用即时自定义提示。

两端的 **设置 → 界面语言** 都提供「跟随系统」、简体中文、繁體中文和 English。跟随系统时，桌面版读取系统语言，网页版读取浏览器首选语言。中文环境按地区或文字选择简体或繁体，其他环境回退到英文。桌面版将偏好保存在 `settings.json`，网页版使用当前站点的本地存储。桌面右上角还可以切换明暗主题。切换语言后可以从主页继续查看上次结果，保留检索词、排序和技能对比。

### Mods 和谱面标签

成绩列表、模组分布与筛选框默认展示图标。指向图标可查看完整名称和缩写。没有适用图标时显示简写，例如无模组的 NM。搜索框不检索 Mods。

标签左侧始终显示英文原文（简体、繁体和英文界面一致）；把指针移到标签上可查看中文释义/英文说明。翻译只影响悬停说明，不改变计数或分母。未知标签保留原文。

![模组图标和中文标签](docs/interaction-mods.png)

## 分析真实玩家

在 **设置 → 在线玩家搜索** 打开 [osu! OAuth 应用页面](https://osu.ppy.sh/home/account/edit#new-oauth-application) 创建应用。名称自定，回调地址可填 `http://127.0.0.1:8000/callback`。把 Client ID 和 Client Secret 粘贴到界面，点 **保存并测试**。验证成功后才写入本机设置。

源码用户也可把 `.env.example` 复制为 `.env`，配置 `OSU_CLIENT_ID` 和 `OSU_CLIENT_SECRET` 后重启。首次分析需要联网，耗时取决于尚未缓存的谱面、标签和 API 限流。玩家资料下方显示本次分析时间，算法版本与限流信息在设置中查看。

## 已实现

[可行性分析与架构设计](docs/可行性分析与架构设计.md) 和 [本地成绩与官方引擎](docs/本地成绩与ppy-osu计算pp可行性.md) 介绍了数据源和分析流程。

- **主界面** 支持玩家搜索、本地成绩和演示。浏览器保留旧版查询链接。
- osu! API v2 客户端：client credentials、token 自动刷新、全局 1 req/s 令牌桶、429/5xx 退避、`x-api-version: 20220705`。
- SQLite 存储与缓存：`users / snapshots / beatmaps / beatmap_difficulty / scores / analyses / jobs`。
- 采集：profile、**best 最多 200（2×100，取全部可得的最好成绩；不含 recent 最近游玩）**、批量谱面（50/批）、按 `(beatmap_id, mods_sig)` 共享的难度属性缓存。
- 分析：Aim / Speed / Reading 三元 pp 模型（Top 200 分量）、表现分（每图最佳加权 + bonus）对账、SR/BPM/AR 分布、排名历史。
- 任务：`POST /analyze` → job → 轮询进度 → 结果落库；重启时把 stale job 标失败。
- 桌面 UI：PySide6/Qt Widgets（`desktop/`）——主界面、卡片、Top 200 表、雷达/柱状/折线/分布图、平台与模组筛选、设置窗口，全部 QPainter 原生绘制；默认走进程内 `LocalApi`；支持 **深色/浅色主题** 与 **简体中文 / 繁體中文 / English** 即时切换；配色、字号/粗体、圆角、徽章、蓝色本地横幅与图表配色对齐 HTML 版。
- 可选浏览器前端：无构建、零 npm 依赖的暗色单页；三元图 / 柱状图 / 折线图用原生 SVG（`--web` 启用）。
- 官方 C# 引擎 POC：`tools/osu-pp-bridge` 引用 `ppy.osu.Game 2026.1204.0`，公开成绩对账 0.00 pp。
- 本地 lazer + stable 接入：`scripts/import_lazer.py` 读 `client.realm` 与 stable 的 `scores.db` + `osu!.db`，合并后跑官方引擎；Top 200 表带 `平台`（lazer / stable）列，显示总 pp、Aim、Speed、Reading、Acc 分量和 IF FC 预计值。
- 桌面版：PyInstaller 窗口化单文件夹 EXE（`run_app.py` + `osu-insight.spec`），自带 PySide6 与 self-contained 官方引擎（不内置谱面文件，按需下载/缓存）；按需绑定 API、检测或选择本地目录；默认不依赖浏览器/HTTP。
- 服务层：`app/services.py`（共享操作）+ `app/local_api.py`（桌面进程内后端，线程化任务）；`app/jobs.py` 的 `analyze_process` / `run_local_import` 供 FastAPI 与桌面端共用。
- 测试覆盖 Qt / 浏览器交互、模拟 API 链路、扩展采集、缓存命中、并发下载、Top 200 表、模组/平台筛选、CL 忽略与 tags 分母、tags 自动补全/缓存合并、官方总分/准确率公式、API 平台判定、模组图标、stable 数据库解析、设置持久化、i18n 覆盖、主题切换、服务层/本地 API/本地任务外键回归、月度 bonus 与三维 pp 拆分（ACC/BONUS 单列）。

## API（FastAPI，可选；桌面版默认走进程内 LocalApi）

> 桌面版默认不启动这个服务；以下接口在 `--web` 模式或源码 `uvicorn app.main:app` 时可用。


| 方法 | 路径 | 说明 |
|---|---|---|
| `GET` | `/api/v1/meta` | 版本、算法 epoch、API 是否配置、演示是否可用、HOME 目录 |
| `GET` | `/api/v1/setup` | API 绑定、lazer/stable 路径、引擎就绪 |
| `POST` | `/api/v1/setup/api` | 验证并保存 osu! API 凭据（`{client_id, client_secret}`） |
| `POST` | `/api/v1/setup/onboarded` | 标记引导已完成 / 稍后设置 |
| `POST` | `/api/v1/players/{user}/analyze?demo=false` | 创建分析任务；`demo=true` 用演示数据 |
| `GET` | `/api/v1/jobs/{job_id}` | 任务状态 / 进度 / 错误 |
| `GET` | `/api/v1/players/{user}` | 最近一次分析结果 |
| `POST` | `/api/v1/comparisons` | 创建对比任务。请求体填写 `source`（api / local / demo）、`player`（字符串 ID）、`kind`（peers / player）。可传 `mode`、分析时间 `stamp`、指定对象 `target` 和 `online`（默认 false） |
| `GET` | `/api/v1/comparisons/{id}` | 读取进度与阶段性分布，完成后返回两种单位的结果或不可比原因 |
| `DELETE` | `/api/v1/comparisons/{id}` | 停止任务并释放临时结果，保留已经计算的玩家摘要 |
| `GET` | `/api/v1/local?mode=official\|all` | 本地 lazer 分析；`official` 仅官网计分，`all` 包含不可计成绩 |
| `GET` | `/api/v1/local/players` | 本地 player 列表（id / username / 成绩数） |
| `GET` | `/api/v1/local?player=<id>&mode=...` | 指定 player 的分析 |
| `GET` | `/api/v1/local/player` | 当前默认本地玩家与排除原因统计 |
| `GET` | `/api/v1/local/plan?mode=official&player=<id>` | 检查缓存、文件变更、重新扫描需求和缺失条件，不启动导入 |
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
  setup.py             凭据验证、本地路径检测和目录选择
  db.py                SQLite 访问 + schema 初始化
  ingest.py            API → Bundle（含难度缓存）
  jobs.py              异步分析任务
  comparison.py        对比任务、排行榜取样与摘要缓存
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
    comparison.py      邻近名次、分布统计与指定玩家比较
    skills3.py         三维 pp 分量聚合、三元图与 ACC 分量拆分
    monthly.py         月度 Top200 pp 曲线（加权和 + bonus）
    pp_components.py   API 分析时补算 pp_aim / pp_speed / pp_reading
    archetype.py       规则原型
    pipeline.py        分析结果组装
desktop/               原生桌面 UI（PySide6/Qt Widgets）
  app.py               应用入口、错误对话框、离屏自检截图
  main_window.py       主窗口、页面与表格
  profile.py           玩家头图、技能环图、走势与代表成绩
  comparison.py        同水平分布与指定玩家对比
  artwork.py           内置图案和玩家图片缓存
  widgets.py           卡片、pill、模组图标、雷达图、柱状图、折线图、分布图
  mod_dialog.py        平台与模组联合筛选窗口
  setup_dialog.py      凭据与本地目录设置
  navigation.py        分析任务状态与玩家输入接口
  theme.py             深色/浅色配色与 QSS
  i18n.py              界面翻译（英文表 + 后端消息模式）
  i18n_tw.py           生成的简→繁字符表（开发时由 scripts/generate_i18n_tw.py 生成）
web/                   可选浏览器前端。profile.js 和 profile.css 负责主页及对比，art/ 存放共享图案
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
tests/                 分析、导入、Qt 和浏览器回归测试
```

## 测试

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

桌面交互测试使用 Qt 离屏平台。浏览器测试会启动临时回环服务和无头浏览器，并使用模拟的凭据验证与导入任务。需要这些测试时安装可选依赖，已安装 Microsoft Edge 的 Windows 机器可以跳过 Chromium 下载。

```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[dev,desktop,webtest]"
.\.venv\Scripts\python.exe -m playwright install chromium
.\.venv\Scripts\python.exe -m pytest -q
```

`tests/test_client.py` 通过 `httpx.MockTransport` 回放 API 请求。需要本地索引的集成检查在没有存档时自动跳过。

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

> 下文保留部分旧版真实数据截图，展示字段和计算案例。当前按钮位置请参考本文开头的操作说明。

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

## Top 200 成绩玩家标签统计 / 月度 pp / 分布曲线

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

![Mods 分布（忽略 CL）与 Top 200 成绩玩家标签统计](docs/screenshot-qt-mods-tags.png)

API 模式读取缓存时也会立即应用最新 tags 缓存（例：mrekk 的 200 张 Top 图全部有 tag）：

![API mrekk Top 200 成绩玩家标签统计 200/200](docs/screenshot-qt-api-tags.png)

**Top 200 成绩玩家标签统计** 单独占一行，两种模式都会显示：

- 使用 **beatmap 页面显示的 related tags**，不是 `.osu` 里谱师填写的 `Tags`；
- 数据来自 API `GET /beatmapsets/{id}` 的 `related_tags`；
- 例如 Marble Soda 的标签是 `skillset/jumps / streams/flow aim / streams/bursts / skillset/alt`；
- **分母是有标签的 Top 200 谱面（空 tags 不计入分母）**；每张图每个 tag 最多计一次；
- 示例：3 张图，Tag 情况为 `{tag1}`、`{tag1, tag2}`、`{}`，则 `tag1 = 2/2 = 100%`、`tag2 = 1/2 = 50%`；
- 标签在简体中文、繁体和英文界面都显示原文（与英文界面一致），悬停可查看翻译释义；
- 旧缓存也会按“含该 tag 的图数 / 有标签的 Top200 图数”重新计算显示，无需重新搜索；
- **自动补全 tags**：API 分析读取 best 200 后，会对缓存中缺失的 beatmapset 自动调用 `GET /beatmapsets/{id}` 拉取 `related_tags`（没有 tag 的结果也会写入空列表缓存，避免反复请求）；本地导入也会对 Top 200 的 mapset 自动补全（需配置 API 凭据）。读取分析结果时还会按当前缓存重算 tags，旧缓存不用重新搜索即可生效；
- 标签补全与 pp 计算并行。缺失的标签按客户端限速请求，已获取的结果分批更新并写入缓存。初次分析的总时间取决于缺失的谱面数量、网络响应和本机算力。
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

排名走势按日期从旧到新排列。本地成绩缺少排名历史时，主页显示月度 Top 200 pp 或单曲 pp 分布。两种模式都可查看 pp 和 SR 分布，API 分析只展示 Top 200。

## 前端路由（可选浏览器版）

没有构建步骤，用 hash 路由区分页面：

```text
#/                         首页（搜索、本地成绩、演示与本次会话的任务）
#/player?user=<name>       玩家分析面板
#/local?player=<id>&mode=  本地成绩面板（lazer + stable 合并，mode=official|all）
```

- 旧链接 ?user=mrekk / ?local=1&mode=all 会自动改写成上面的 hash；
- 浏览器前进/后退可用；
- 离开结果页后，可用首页的「继续查看」返回上次的表格位置。

## 模组筛选 pp

点击结果页右侧的 **筛选成绩**，在同一个窗口选择平台和模组。每个平台显示对应成绩数量，空平台不可选。

![平台与模组筛选](docs/interaction-dialog.png)

- **✓** 表示必须包含，**×** 表示必须排除，留空则不限。同一模组的两个条件互斥。
- 选 **✓ HR** 和 **× DT(NC)** 时，HRHD、HRFL 等符合条件的成绩计入，带 DT 或 NC 的成绩排除。
- DT 与 NC 合并处理，CL 可单独筛选。只选择平台也能重算。所有条件留空且选择全部平台时，会统计整个成绩池。
- 点 **应用筛选** 后显示独立结果。点 **编辑筛选** 可以继续修改，**取消** 留下已应用的条件。

```text
从「全部已计分成绩」里按上述规则筛选（本地用完整存档，API 用 best 200）
→ 每张谱面只取最高 pp 的一条
→ 按 pp 降序，全部命中谱面参与 Σ pp_i × 0.95^i（最多 1000 条）
→ + bonus pp = 416.6667 × (1 - 0.995^N)，N = 命中唯一谱面数（上限 1000）
```

- 结果卡片提供**筛选后表现分**、加权和、匹配成绩、唯一谱面和前 200 条成绩表。条件标签用「含」「不含」加图标展示。结果表在 SR 右侧显示评分：SR 使用与 Top 200 一致的官方星等气泡，评分使用 lazer 徽章；旧缓存缺少精确评级时按准确率推导。
- API 侧「无任何模组条件 + 平台 = 全部」时结果直接等于官方 pp（bonus 按官方总分反推）；其它情况 bonus 按命中谱面数估算；
- 本地模式基于完整存档计算；API 模式基于 best 200（旧缓存只有 Top100 时会提示刷新）。

![筛选结果](docs/interaction-filter.png)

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

应用离线提供 69 个 [osu! wiki 模组图标](licenses/OSU-ASSETS.md)，保存在 `web/icons/mods/`。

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

玩家昵称右侧的 **刷新** 会重新获取在线成绩或重算当前本地玩家的数据。普通搜索、打开历史结果和本地分析入口都优先读取缓存；只有刷新（或选择 **重新扫描所有玩家**）才重新计算。演示数据固定，无需刷新。

- 本地刷新只更新当前玩家，其他玩家的索引条目会保留。新增账号后，可在玩家菜单选择 **重新扫描所有玩家**。
- 任务进行中可以回到首页，重复打开同一任务会显示已有进度。进度连接中断后点 **重试** 会尝试重新连接。
- 本地导入失败时先看界面提示，需要排查细节时再展开 **错误详情**。如有上次结果，可先返回查看。

### 重算失败怎么排查

**最常见：lazer 更新后报 `FAILED: ... no players found`（`--list-players` 显示 `local scores: 0`）**。

- 原因：lazer 升级（如 2026-12-24 升到 `2026.1223.1.0`）会改 Realm schema；bridge 编译的 `ppy.osu.Game` 版本较旧时，打开 `client.realm` 副本会触发迁移并变成 0 条成绩（原始 `client.realm` 不受影响，因为先复制再读）。
- 处理：把 [tools/osu-pp-bridge/osu-pp-bridge.csproj](tools/osu-pp-bridge/osu-pp-bridge.csproj) 里两个 `ppy.osu.Game*` 包升到 NuGet 最新（当前 `2026.1204.0`），执行 `dotnet build tools/osu-pp-bridge`，再点刷新或跑 `python scripts/import_all_players.py --offline`。
- 现在脚本会直接提示：`client.realm returned 0 scores. The installed lazer Realm schema is likely newer than the ppy.osu.Game version ...`。
- 2026-12-25 修复后实测：Realm 读到 3,349 条（Uzsoft 3,326），本地 official 1,318 条，与 API best 200 逐条对账 **max |Δ| = 0.0115 pp**（200/200 匹配）。

**桌面版本地分析显示 `exit 1` / 本地重算失败（v0.2.1 增强诊断）**：

- 错误页的 **错误详情** 保留原始报错，完整日志写入 `%LOCALAPPDATA%\osu-insight\logs\local_import.log`；
- 同时检查 `logs/cli_error.log` 和 `logs/app.log`。分享日志前请移除个人路径和凭据信息。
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

![Top 200 成绩表](docs/interaction-top.png)

按 `Ctrl+F` 搜索表格。点列名更改排序，缺失数值始终排在后面，`#` 保留原排名。表格展示最多 200 条每图最佳成绩。在线模式读取玩家的 best 成绩，本地模式在所选的计分范围内取每张谱面的最高 pp。演示使用 8 张谱面的元数据及 32 条合成记录，分项和满连估计由随附的 pp 引擎预先计算。

| 栏目 | 如何阅读 |
|---|---|
| #、谱面、平台 | 原排名、歌曲、曲师、难度与 stable / lazer 来源。点歌名打开谱面；悬停谱面名称不再弹出提示。 |
| SR、评分、Mods、Acc | 加模后的星数、osu!lazer 排行榜样式的评分徽章（SS/S/A/B/C/D，含银牌变体）、模组图标和准确率。悬停 Mod 图标看名称。lazer 的徽章是程序绘制、没有官方图片文件，本项目按其 `DrawableRank` 样式重绘；F 使用 lazer 失败配色，E 不是 lazer 评级，仅作失败配色回退。 |
| 总 pp | 该成绩的表现分；该列和各项分量数字不显示悬浮提示。 |
| Aim pp、Speed pp、Reading pp、Acc pp | 瞄准、速度、读图与准确率分量。总 pp 由这些分量按公式合成，不能直接相加。 |
| IF FC pp | 保持当前准确率，按零失误和满连击重算的预计总 pp。 |
| Combo、Miss、日期 | 实际连击和最大连击、失误次数与成绩日期。红色数字标出有失误的成绩。缺失数据用「—」表示，真实的零值保留为 0。 |

窗口变窄时先收起四项分量，空间允许就保留 IF FC；评分始终保留。**精简列** 会保留当前排序列。手机上可以在歌名下查看星数、准确率和模组。点 **全部列** 可横向浏览所有数据。

旧版缓存、缺少谱面或引擎无法计算时，部分分量和 IF FC 可能显示「—」。在谱面和引擎就绪后刷新当前玩家即可重算。按模组筛选的结果另表显示，保留权重列；SR 使用官方星等气泡，评分位于 SR 右侧。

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
- 三维技能模型卡片高度约为原布局的 1.5 倍，左侧 Aim / Speed / Reading 三角图上下顶满空间并放大，右侧数据区适当收窄；右侧从上到下为瞄准、速度、读图、ACC、Bonus 五行，随后一行是最高 SR 和 Top 20 平均 SR，最后一行是注释；没有分隔线；
- 前五行左侧分别为 `瞄准-xx.xx%`（三项使用对应轴颜色）以及 `ACC`、`Bonus`，右侧为白色加粗的 `xxx pp`；
- 三元图百分比由这三项原始分量占比决定；ACC 用官方 `pp_accuracy` 的加权和，BONUS 用账号 bonus，两者不进三元图；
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

- **API 配额**　每个 API 客户端默认以每秒一次的间隔请求。联网对比任务串行运行，避免同时批量查询多组玩家。请遵守 [osu! API 使用限制](https://osu.ppy.sh/docs/index.html)。
- **没有全量历史**：API 单人上限实测为 `best` 200 条、`recent` 100 条（offset 再深返回空），没有「列出全部成绩」的接口。应用只取 best 200（全部可得的最好成绩），不混入 recent。完整成绩只能来自本地存档（自己的账号）；历史 pp 曲线需要自己定期快照（`user_snapshots` 已建表）。
- **排行榜覆盖**　同水平卡片只比较可获取且可计算的邻近玩家，无法保证每次有完整 100 人。
- **算法版本**　在线总 pp 采用玩家资料。三项分量由本机官方引擎计算，可能受版本和谱面可用性影响。旧的 rosu-pp-py 实验仅供参考。
- **data.ppy.sh 许可**：仅限统计分析与测试；公开部署前必须先联系 `contact@ppy.sh`。

## Roadmap

- [x] Phase 0：OAuth 链路、API 客户端、限流
- [x] Phase 1：SQLite 缓存、Top 100 采集、三维 pp 三元图、Top Plays、演示模式
- [x] 官方 C# 引擎 POC：`ppy.osu.Game 2026.1204.0`，公开成绩对账 0.00 pp
- [x] 本地 lazer 接入：Realm → 官方引擎 → Top Plays 列
- [x] 玩家主页、同水平分布、指定玩家对比与代表成绩跳转
- [ ] Phase 2：快照趋势、稳定性、FC 缺口、近况/潜力 pp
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
