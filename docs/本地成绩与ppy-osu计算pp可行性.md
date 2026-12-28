# 用 ppy/osu 的代码 + 本地成绩计算 pp：可行性分析

> 调研日期：2026-11-14　|　结论：**能做，而且不需要编译整个 osu! 游戏**；主要工作量不在算法，而在"本地成绩读取"和"版本对齐"。
>
> 相关：[可行性分析与架构设计](可行性分析与架构设计.md) · [README](../README.md)

---

## 0. 结论

**引擎层面：可行。** `ppy/osu` 的难度/pp 计算器已经以 NuGet 包形式发布（`ppy.osu.Game` / `ppy.osu.Game.Rulesets.Osu`）。官方 `osu-tools` 的 `PerformanceCalculator` 就是引用这些包，而不是编译整个游戏。你完全可以写一个小的 C# 控制台，加载本地 `.osu`，把本地成绩填进 `ScoreInfo`，调用 `CreateDifficultyCalculator` + `CreatePerformanceCalculator`，输出 JSON。

**数据层面：需要桥接。** ppy/osu 不会直接读取 osu!stable 的 `Scores.db`，也不会自动读取 lazer 的 `client.realm`。你需要：

1. 从本地成绩库取出：谱面（md5 / id）、mods、300/100/50/miss、max combo、total score、是否 legacy；
2. 找到对应的 `.osu` 文件；
3. 构造 `ScoreInfo`，再交给计算器。

**版本层面：必须对齐。** 这是最容易翻车的地方：

- `osu-tools` 的 `PerformanceCalculator.csproj` 当前 pin 的是 `ppy.osu.Game 2026.702.1`；
- 线上成绩处理服务 `osu-queue-score-statistics` 的 master 当前 pin 的是 `ppy.osu.Game 2026.1026.0`；
- 两者不一致。**不要假定 `osu-tools` 直接算出的就是线上 pp**，要用 `2026.1026.0` 并做对账。

**本机现状：**

| 项 | 状态 |
|---|---|
| .NET 10 运行时 | 已安装 `10.0.13` |
| .NET 10 SDK | **未安装**（`dotnet --list-sdks` 为空） |
| osu!lazer 数据 | `%APPDATA%\osu\client.realm` 约 **12.5 MB**；`files` **32,754 个文件 / 7.7 GB**（hash 命名，无扩展名） |
| osu!stable 数据 | `%LOCALAPPDATA%\osu!\scores.db` 只有 **171 B**（几乎为空） |
| stable 谱面 | `Songs` 下 **502 个文件夹 / 2951 个 `.osu`** |
| Replays / lazer exports | 未发现 `.osr` |
| 结论 | 谱面充足；**本地成绩很可能主要在 lazer Realm**，这是主要读取难点 |

**工作量估计：**

| 目标 | 估计 |
|---|---|
| 用 API 上的已知成绩做 C# 对账（go/no-go） | 1–2 天 |
| 本地 `.osu` + JSON 成绩 → pp | +1 天 |
| 读 lazer `client.realm` 并映射谱面 | +2–4 天 |
| 读 stable `Scores.db`（如需） | +1–2 天 |
| 集成到现有 Python 应用 | +0.5–1 天 |

---

## 1. 关键事实核对

### 1.1 不需要编译整个游戏

`osu-tools` 的 `PerformanceCalculator.csproj`：

```xml
<TargetFramework>net10.0</TargetFramework>
<PackageReference Include="ppy.osu.Game" Version="2026.702.1" />
<PackageReference Include="ppy.osu.Game.Rulesets.Osu" Version="2026.702.1" />
```

这说明：**难度/pp 计算器是一个可引用的库**，不是必须启动游戏才能用。你只需要 .NET 10 SDK + NuGet 还原。

`osu-tools` 已有命令：

| 命令 | 用途 | 对本地成绩的帮助 |
|---|---|---|
| `performance score <score-id> <client-id> <secret> --json` | 算线上成绩的 pp | 可做对账，但不是本地 |
| `performance replay <file.osr> <client-id> <secret> --json` | 算 `.osr` replay 的 pp | 有 replay 时最省事 |
| `performance legacy-score <score-id> <ruleset-id> ...` | 算线上 legacy 成绩 | 仅线上 |
| `difficulty <file.osu> -m HD -m HR --json` | 算 SR/难度属性 | 可直接用本地谱面 |
| `legacy-score-conversion <file.osu> --greats ... --max-combo ... --score ...` | 本地 legacy 成绩 → 标准化总分 | 不是 pp，但证明了本地 `ScoreInfo` 构造路径 |

> 注意：`osu-tools` 的 `performance` 子命令都要求 API client id/secret；`difficulty` 和 `legacy-score-conversion` 可以完全离线使用本地 `.osu`。

### 1.2 版本对齐

| 项目 | 版本 / 日期 | 含义 |
|---|---|---|
| `ppy.osu.Game` NuGet 最新 | **2026.1026.0**（2026-10-26） | 当前可用的最新引擎 |
| `osu-tools` 的 pin | **2026.702.1** | 2026-07-02 的包，**与 live 不一致** |
| `osu-queue-score-statistics` master 的 pin | **2026.1026.0** | 线上成绩处理服务使用的版本，强信号 |
| `ppy/osu` 最新 lazer release | 2026.1005.0-lazer | 比 NuGet 包旧 |
| `osu-infrastructure` wiki | 2024.1104.0 | 明显是旧的全量重算记录，别拿来当当前版本 |

**结论：以 `2026.1026.0` 为基准做 POC**，再用已知成绩对账。若线上已部署更新版本，可能还要往上试 `2026.916.0` / `2026.1026.0` 之后的包。

### 1.3 本地数据现状

- **lazer**：`%APPDATA%\osu\client.realm` 约 12.5 MB，文件里有 `Score` / `Statistics` 等标记；大概率包含本地成绩，但尚未实际解析。
- **stable**：`%LOCALAPPDATA%\osu!\scores.db` 仅 171 B，基本没有成绩；`Replays` 目录不存在。
- **lazer `files`**：**32,754 个文件 / 7.7 GB**，全部是 hash 命名、无扩展名的内容寻址文件；`.osu` 也在里面，必须通过 `RealmFileStore` / `BeatmapInfo.Files` 解析，不能按扩展名扫。
- **stable 谱面**：`Songs` 有 2951 个 `.osu`，可作为 lazer 谱面匹配的兜底。
- **lazer `exports`**：为空；没有导出的 `.osr`。

> 也就是说：**"本地成绩"很可能主要在 lazer Realm，而不是 stable Scores.db**。谱面文件 lazer 自己有（7.7 GB），但需要走 Realm 的文件引用，而不是直接找 `.osu`。这会影响实现顺序，见第 5 节。

---

## 2. 三条可行路线

### 路线 A：直接用 `osu-tools`（最快验证，但不适合最终产品）

```powershell
cd osu-tools\PerformanceCalculator
dotnet run -- performance score <score-id> <client-id> <client-secret> --json
dotnet run -- performance replay <file.osr> <client-id> <client-secret> --json
dotnet run -- difficulty "C:\...\map.osu" -m HD -m HR --json
```

优点：代码现成，1 天内能跑通。
缺点：

- `performance` 需要 API 凭据，且只能算线上成绩/replay；
- 包版本 pin 在 `2026.702.1`，与 live 不一致；
- 不能直接喂 stable `Scores.db` 或 lazer Realm 里的任意成绩。

适合：**第一天做 go/no-go 验证**，不适合做本地成绩产品。

### 路线 B：自定义 C# helper（推荐）

写一个 `osu-pp-bridge` 控制台：

```
输入 JSON: { beatmap_path, mods_bitmask, n300, n100, n50, nmiss, max_combo, total_score, is_legacy }
输出 JSON: { pp, stars, aim, speed, accuracy, ... }
```

引用：

```xml
<PackageReference Include="ppy.osu.Game" Version="2026.1026.0" />
<PackageReference Include="ppy.osu.Game.Rulesets.Osu" Version="2026.1026.0" />
```

本地成绩由 Python 或 C# 从 stable DB / lazer Realm 读出后，批量喂给它。优点：

- 完全离线（谱面本地）；
- 可以批量、缓存难度；
- 版本可控；
- 不受 `osu-tools` 的 CLI 限制。

### 路线 C：`.osr` replay 直读

`LegacyScoreDecoder` 可以直接解析 `.osr`，`ReplayPerformanceCommand` 已经封装好；只要把 beatmap 查找改成"本地按 MD5 匹配"即可离线。

优点：**不用解析 Scores.db / Realm**，replay 里已有 counts、mods、combo、score。
缺点：本机没有 `Replays`/`exports`；如果用户不保存 replay，就没有数据。

---

## 3. 推荐架构

```
本地数据源
  ├─ osu!lazer  client.realm  ──┐
  ├─ osu!stable Scores.db     ──┤
  └─ .osr replay              ──┘
            │
            ▼
   Python/C# 读取器
   - 找到谱面 (.osu)
   - 取 mods / counts / combo / score
            │ JSON
            ▼
   osu-pp-bridge (C#, net10.0)
   - ppy.osu.Game 2026.1026.0
   - 构造 ScoreInfo
   - DifficultyCalculator + PerformanceCalculator
            │ JSON
            ▼
   osu-insight (FastAPI)
   - 缓存 / 展示 / 对账
```

**为什么用独立进程：**

- 不需要 Python↔.NET 互操作（pythonnet 也可以，但部署麻烦）；
- 一次启动，批量算分；
- 崩溃隔离；
- C# 侧只依赖 NuGet，不依赖游戏 UI。

**缓存设计：**

- 难度：`(beatmap_md5, mods_sig)`，一次计算可复用于同一张图的多个成绩；
- pp：`(beatmap_md5, mods_sig, n300, n100, n50, nmiss, max_combo, total_score)`；
- 100 个成绩冷启动约 1 分钟（C# 难度约 0.5s/图）；之后毫秒级。

---

## 4. C# 最小实现路径

### 4.1 加载本地 `.osu`

复制 `osu-tools` 的 `ProcessorWorkingBeatmap`（约 80 行，MIT）：

```csharp
var working = new ProcessorWorkingBeatmap(@"C:\path\to\map.osu");
var ruleset = new OsuRuleset();
```

`ProcessorWorkingBeatmap` 继承 `WorkingBeatmap`，只用 `BeatmapDecoder` 读文件，不需要音频/纹理/皮肤。

### 4.2 构造本地成绩

```csharp
using osu.Game.Beatmaps.Legacy;
using osu.Game.Database;
using osu.Game.Rulesets.Mods;
using osu.Game.Rulesets.Osu;
using osu.Game.Rulesets.Scoring;
using osu.Game.Scoring;
using osu.Game.Scoring.Legacy;

var ruleset = new OsuRuleset();
var working = new ProcessorWorkingBeatmap(osuPath);

// stable 的 mods 位标志 -> lazer Mod[]
var mods = ruleset.ConvertFromLegacyMods((LegacyMods)legacyMods).ToList();

// stable 成绩必须加 Classic，pp 才会走 stable 的滑条判定
mods.Add(ruleset.CreateMod<ModClassic>());

var score = new ScoreInfo(working.BeatmapInfo, ruleset.RulesetInfo)
{
    IsLegacyScore = true,
    LegacyTotalScore = totalScore,
    TotalScore = totalScore,
    MaxCombo = maxCombo,
    Mods = mods.ToArray(),
};

score.Statistics[HitResult.Great] = n300;
score.Statistics[HitResult.Ok] = n100;
score.Statistics[HitResult.Meh] = n50;
score.Statistics[HitResult.Miss] = nmiss;

// 补 maximum statistics + 标准化 accuracy/rank/total score
LegacyScoreDecoder.PopulateMaximumStatistics(score, working);
StandardisedScoreMigrationTools.UpdateToLatestScoring(score, working);

// 难度 + pp
var difficulty = ruleset.CreateDifficultyCalculator(working).Calculate(score.Mods);
var performance = ruleset.CreatePerformanceCalculator()!.Calculate(score, difficulty);
Console.WriteLine(performance.Pp);
```

要点：

- **`ModClassic` 必须加**：`OsuPerformanceCalculator` 用 `OsuModClassic.NoSliderHeadAccuracy` 决定是否走 classic 滑条逻辑；stable 成绩不加会算成 lazer 口径。
- **`IsLegacyScore = true`**：告诉迁移工具按 legacy 方式处理 accuracy / total score。
- **`LegacyTotalScore`**：pp 计算里的 `OsuLegacyScoreMissCalculator` 需要它；stable 的 total score 直接填。
- **`PopulateMaximumStatistics`**：补 `LargeTickHit` / `SmallTickHit` / `LegacyComboIncrease` 等最大统计；注意它内部会再算一次难度，批量时最好缓存。
- **`UpdateToLatestScoring`**：当前 master 的入口；如果你用的包版本里只有 `UpdateFromLegacy(score, working)`，等价调用即可。
- **lazer 成绩**：`IsLegacyScore=false`，直接用 Realm 里的 `Statistics`/`Mods`，不要加 `ModClassic`（除非成绩本身带 `CL`）。

### 4.3 输出

```csharp
var result = new {
    pp = performance.Pp,
    stars = difficulty.StarRating,
    aim = ((OsuDifficultyAttributes)difficulty).AimDifficulty,
    speed = ((OsuDifficultyAttributes)difficulty).SpeedDifficulty,
    accuracy = score.Accuracy * 100,
    max_combo = score.MaxCombo,
    statistics = score.Statistics,
};
Console.WriteLine(JsonSerializer.Serialize(result));
```

`OsuDifficultyAttributes` 还有 `ReadingDifficulty`、`FlashlightDifficulty`、`SliderFactor`、`SpeedNoteCount` 等，可直接给六维画像使用。

---

## 5. 本地成绩读取

### 5.1 lazer `client.realm`（本机主要来源）

`client.realm` 是 Realm 数据库，`osu.Game` 里的 `ScoreInfo` / `BeatmapInfo` 就是 Realm 模型。

可行做法：

1. 复制 `client.realm` 到临时目录（避免游戏运行时锁库）；
2. 在 C# 里用 `osu.Game.Database.RealmAccess` 或 `RealmConfiguration` 打开；
3. 查询 `ScoreInfo`，取 `Statistics`、`Mods`、`MaxCombo`、`TotalScore`、`BeatmapInfo`；
4. 用 `BeatmapInfo.Hash` / `OnlineID` 去 stable `Songs` 里匹配 `.osu`（或从 osu! 下载）。

风险：

- **没有官方"离线读取 Realm"的公开 API**；`RealmAccess` 依赖 `osu.Framework` 的 `Storage` / update thread，直接放进控制台需要一点适配。
- Realm schema 版本要匹配；用旧版 `ppy.osu.Game` 打开更新后的库会触发迁移（2026-12-24 lazer 升到 `2026.1223.1.0` 后，`2026.1026.0` 的 bridge 打开副本直接被迁移成 0 条成绩，`--list-players` 输出 `local scores: 0`，本地重算报 `no players found`）。**先复制，再只读打开**；更新到 NuGet 最新 `2026.1204.0` 后恢复正常（读 3,349 条，与 API best 200 对账 max|Δ|=0.0115 pp）。
- lazer 的 `files` 是 **32,754 个 hash 命名、无扩展名** 的文件；不能直接 `Get-ChildItem *.osu` 找谱面，必须走 `RealmFileStore` / `BeatmapInfo.Files` 解析。也可以用 stable `Songs` 的 2951 个 `.osu` 按 MD5/ID 兜底。
- 如果 lazer 正在运行，直接读可能被锁；先退出或复制。

工作量：**2–3 天**（读取 + 谱面匹配 + 对账）。

### 5.2 stable `Scores.db`

stable 的 `Scores.db` 是二进制格式，没有官方读取器；社区有解析库/文章。需要的字段：

- beatmap MD5
- count300 / count100 / count50 / geki / katu / miss
- total score / max combo
- mods 位标志
- 时间戳

流程：

1. 解析 `Scores.db`；
2. 计算 `Songs/**/*.osu` 的 MD5，建立 `md5 -> path`；
3. 按 MD5 匹配；
4. 构造 `ScoreInfo`（同 4.2）。

本机 `scores.db` 只有 171 B，**没有足够的本地成绩做端到端验证**；如果改用 stable，需要你确认成绩库路径/账号。

工作量：**1–2 天**（格式解析 + 边界版本）。

### 5.3 `.osr` replay（最省事）

`LegacyScoreDecoder` 直接解析 `.osr`，里面已经有 counts / mods / combo / score；只需要把 beatmap 查找改成"本地 MD5 匹配"。

本机 `Replays` / `exports` 为空；如果你以后保存 replay，这是最快的路径。

---

## 6. 版本对齐与对账（最重要）

### 6.1 为什么不能直接用 `osu-tools`

- `osu-tools` 的 `PerformanceCalculator.csproj` pin `2026.702.1`；
- 线上 `osu-queue-score-statistics` pin `2026.1026.0`；
- 2026-07-03 有一次 pp/SR 大改（Reading、harmonic speed、flow aim、miss penalty 等），不同包版本的绝对值不能假定一致。

### 6.2 对账方法

1. 选 20–50 个你知道线上 pp 的成绩（API 的 `score.pp` 即可）；
2. 用 C# helper 以相同的谱面、mods、counts、combo、total score 计算；
3. 比较 `pp` 与 `stars`：

| 指标 | 目标 |
|---|---|
| 单成绩 pp 偏差 | ≤ 0.5 pp |
| 20 个成绩中位偏差 | ≤ 0.5 pp |
| 最大偏差 | ≤ 2 pp |
| SR 偏差 | ≤ 0.01★ |

4. 若系统性偏差：
   - 换 `ppy.osu.Game` 版本（`2026.916.0` / `2026.1026.0` / 更新）；
   - 检查 `ModClassic`、`IsLegacyScore`、`LegacyTotalScore`；
   - 检查 `PopulateMaximumStatistics` / `UpdateToLatestScoring`；
   - 检查 mods 位标志（NC→DT、PF→SD、ScoreV2）；
   - 检查谱面版本（MD5 是否匹配成绩记录）。

### 6.3 建议先做的 go/no-go

**不要先写本地 DB 解析器。** 先做：

1. 安装 .NET 10 SDK；
2. 新建 `osu-pp-bridge` 控制台，引用 `2026.1026.0`；
3. 复制 `ProcessorWorkingBeatmap`；
4. 硬编码一个已知 API 成绩（counts/mods/combo/total score）+ 本地 `.osu`；
5. 对比线上 pp。

如果这一步偏差 ≤ 0.5 pp，再投入本地 DB/Realm 解析；如果偏差大，先解决版本/口径，不要往下堆代码。

---

## 7. 风险与工作量

| 风险 | 概率 | 影响 | 缓解 |
|---|---|---|---|
| NuGet 包版本与 live 不一致 | 高 | 高 | 用 `2026.1026.0`；20+ 成绩对账；必要时换版本 |
| lazer Realm 读取/schema 不兼容 | 中高 | 高 | 复制库、只读打开、用匹配版本；先做小样本 |
| stable `Scores.db` 解析错误 | 中 | 中 | 用已知成绩对账；先支持常见版本 |
| `ModClassic` / legacy 统计口径错误 | 中 | 高 | 对照 `osu-tools` 的 `LegacyScoreConversionCommand`；逐项校验 |
| 谱面 MD5 不匹配（图更新） | 中 | 中 | 用 `OnlineID` 兜底；标注跳过 |
| .NET SDK / NuGet 还原 | 低 | 低 | `winget install Microsoft.DotNet.SDK.10`；预留 1 GB |
| 游戏运行时锁 Realm | 中 | 中 | 复制 `client.realm` 再读 |
| 性能（大量本地成绩） | 低 | 低 | 难度按 `(map, mods)` 缓存；批量进程 |
| 许可/品牌 | 低 | 低 | 代码 MIT；不打包游戏资源；注明 not affiliated |

**总工作量：**

- API 成绩验证：**1–2 天**
- 本地 lazer 成绩：**4–6 天**
- 本地 stable 成绩：**+2 天**
- 集成到现有应用：**+1 天**

---

## 8. 建议执行顺序

1. **安装 .NET 10 SDK**（`winget install Microsoft.DotNet.SDK.10`），确认 `dotnet --list-sdks` 有 10.x。
2. **最小 C# 工程**：引用 `ppy.osu.Game 2026.1026.0` + `ppy.osu.Game.Rulesets.Osu`，复制 `ProcessorWorkingBeatmap`。
3. **单个已知成绩对账**：本地 `.osu` + 硬编码 counts/mods/combo/total score → pp；和线上 `score.pp` 比。
4. **批量**：输入 JSON，20–50 个成绩，覆盖 NM/HD/HR/DT/HDHR/HDDT/FL、长图/滑条图。
5. **本地 lazer Realm**：复制 `client.realm`，读取 `ScoreInfo`，用 `RealmFileStore` / `BeatmapInfo.Files` 解析 `.osu`（stable Songs 兜底）；小样本对账。
6. **集成**：Python 侧把 `pp_engine` 设为 `official`，调用 `osu-pp-bridge`；缓存结果；UI 标注"官方引擎 / 2026-1026"。
7. **保留 rosu-pp**：批量/实时 what-if 继续用 rosu-pp（快，但旧算法）；精确 pp 用官方 C#。

---

## 9. 最终判断

| 问题 | 回答 |
|---|---|
| 能用 ppy/osu 的代码算 pp 吗？ | **能**，用 NuGet 包，不必编译整个游戏 |
| 能结合本地成绩吗？ | **能，但要写桥接**；ppy/osu 本身不读 `Scores.db` / `client.realm` |
| 精度能到线上吗？ | **可以做到很接近**，前提是版本对齐 + 20+ 成绩对账 |
| 最大难点 | 本地 lazer Realm / stable DB 的读取，以及版本对齐 |
| 建议先做什么 | .NET 10 SDK + 一个已知成绩的 C# POC；先别写 DB 解析器 |
| 值不值得做 | 如果产品要"精确 pp / 官方口径"，值得；如果只要"相对强弱"，rosu-pp 已够 |

---

## 10. POC 实测结果（2026-11-14）

这一节是实际跑出来的，不是估算。

**环境：**

- 通过 `dotnet-install.ps1 -Channel 10.0` 安装了 **.NET SDK 10.0.404**（per-user）；
- 新建 `tools/osu-pp-bridge`，引用 `ppy.osu.Game 2026.1026.0` + `ppy.osu.Game.Rulesets.Osu`；
- 复制 `osu-tools` 的 `ProcessorWorkingBeatmap` 为 `LocalWorkingBeatmap`；
- 实现 JSON 输入：本地 `.osu` + `mods_json` / `mods` + full `statistics` + `accuracy` + `max_combo` + `total_score`。

**公开成绩对账（无需 OAuth）：**

`https://osu.ppy.sh/scores/{id}` 的 HTML 里有 `<script id="json-show">`，包含官方 `pp`、`statistics`、`mods`、`accuracy`、`max_combo`。用 `scripts/public_score_pp.py` 自动抓取、下载 `.osu`、构造输入、跑 bridge：

| score | mods | 官方 pp | bridge pp | 偏差 |
|---|---|---|---|---|
| `7872075703` | HR | 99.79 | 99.79 | **0.00** |
| `7507601719` | HDHR | 116.065 | 116.06 | **-0.00** |

```powershell
python scripts/public_score_pp.py 7872075703
python scripts/public_score_pp.py 7507601719
```

**本地 lazer Realm：**

- 复制 `%APPDATA%\osu\client.realm` 到临时目录，用 `osu.Game.Database.RealmAccess` 成功读取；
- 共 **2,860 条**本地成绩；
- 取其中 `online_id=7872075703` 的成绩：`accuracy=97.71`、`mods=[HR]`、full `statistics`、`max_combo=907`、`total_score=1017885`；
- 用 Realm 里的字段构造输入，bridge 输出 **99.79 pp**，与官网一致。

```powershell
Copy-Item "$env:APPDATA\osu\client.realm" "$env:TEMP\client-copy.realm"
dotnet run --project tools/osu-pp-bridge -- --realm "$env:TEMP\client-copy.realm"
```

**结论：**

- 引擎/版本对齐 **已通过**：`2026.1026.0` 能复现当前官网 pp；
- 本地 lazer 成绩 → `ScoreInfo` → pp 的路径 **已打通**；
- 带 `DA` / 自定义 `DT` 速率 / `AL` / `RX` 的成绩在官网上通常是 `pp: null`（不可计 pp），bridge 仍能算出数值，但不能作为官方对账样本；
- 还差的是"批量本地成绩 → 自动选图 → 缓存 → UI"的产品化，而不是算法。

### 10.1 接入现有 app（2026-11-14）

这部分也已完成，且支持**指定 player**与**两种 pp 口径**。

**按 player 过滤：**

- 本机 `client.realm` 有 **8 个 player**；主号 `Uzsoft` 2,846 条，其余是少量导入/好友成绩；
- `scripts/import_all_players.py` 一次性为所有 player 生成 `data/local_players/<id>/` 与索引；其中 4 个有可分析成绩；
- `scripts/import_lazer.py --list-players` 列出；`--player Uzsoft`（或数字 id）只计算单个；
- 应用 banner 里出现 **player 下拉框**，切换即加载对应 `data/local_players/<id>/…`；
- `GET /api/v1/local?player=<id>&mode=official|all`。

**批量计算：**

- `scripts/import_lazer.py --player Uzsoft`：
  - 复制 `client.realm`，读 2,860 条；
  - 选中 `Uzsoft` 的 2,846 条；
  - 过滤到可计算成绩 2,751 条；
  - 优先从 `data/offline_maps/` 解析 `.osu`，其次 stable `Songs`，最后才按 id 下载；
  - 调 `osu-pp-bridge` 批量算官方 pp；
  - 生成 `data/local_official.json`、`data/local_all.json`、`data/local_player.json`。

**完全离线图库：**

- `osu-pp-bridge --export-maps <realm-copy> <files-dir> <out-dir>`：
  - 用 `RealmFileStore` + `BeatmapInfo.File.GetStoragePath()` 从 lazer `files` 取 `.osu`；
  - 本机导出 **3,687** 张谱面，缺失 **0**；
  - `scripts/export_offline_maps.py` 封装为一条命令；
- `import_lazer.py --offline` / `import_all_players.py --offline` 禁止 HTTP 下载；
- 本机 2,751 条成绩在 `--offline` 下全部解析成功，没有新增下载。

**两种口径：**

| 口径 | 成绩数 | Top100 加权和 | 说明 |
|---|---|---|---|
| 仅官方计分 | **1,265** | **1,880** | 只保留官网会计 pp 的成绩 |
| 包含全部成绩 | **2,751** | **2,799**（参考） | 含官网不计 pp 的成绩 |

> `AL` 是 **Alternate**，官网可计 pp；之前误把它当 unranked，排除了 177 条（其中 65 条在 API top100）。同时官方 best 是**每张图只取一个最佳成绩**，本地同图多次成绩需要先去重。修正后本地 Top100 加权和 **1,880.24**，与 API top100 **1,880.24 完全一致**。  
> 本地 `career` 再加 bonus 341 ≈ **2,221**；官方 2,280 的剩余差额来自账号 bonus/历史游玩口径，不是 Top100 缺失。  
> 本地「准确率」改为官方总准确率口径：对去重后的每图最佳成绩（按 pp 降序、最多 1000 条）做 `0.95^i` 加权平均（`accuracy_scope = "official-weighted"`）；实测本地 official 87.72% 与 API 资料页 `hit_accuracy` 87.72% 一致（旧实现简单平均 76.61%）。  
> 官方总分只取 **Top100（每图最佳）**；算 best200 会额外加权第 101–200 名，结果会高于官方，不可用来对总分。

排除的 **1,486** 条原因（部分）：

- `DA` 1,091、`RX` 13；
- 自定义速率 `DT/NC/HT`（1.1、1.25、2.0 等）；
- `Loved` 79、`Graveyard` 134、`Pending/None`；
- 无 online score 8。

**UI：**

- 顶部 **“本地 lazer”** 按钮；
- 本地没有全球排名，因此不显示全球排名卡；`游玩次数` 显示总次数，下面单独显示计分成绩数；
- **Top 200 tags** 单独一行（beatmap 页面 `related_tags`，不是 `.osu` 谱师 Tags；只统计有 tag 的谱面，空 tags 不进入分母；缓存 `data/related_tags.json`）；
- **月度 Top200 pp** 折线图（仅本地模式；API 不计算/显示）：每月取截至当月底全部成绩 → 按谱面去重 → 取 Top200 → `Σ pp_i × 0.95^i`；
- **Top 200 成绩表**：主表展示最多 200 条每图最佳成绩；星数/PP 分布的 Top 档同步为 200 条；Mods、Tags、`accuracy_top200`、三维技能、月度 pp 统一为 Top 200 口径；
- **本地 Top 缺失原因**：① 旧代码固定只显示 100 条；② 导入默认 `--limit 3000` 截断（3,162→3,000，已改默认 0=全部）；③ 两个缺图 bug：`resolve_map` 在 `--offline` 时没查 `data/lazer_maps/` 缓存（15 图/22 条，含 Stark Raving Mad 166350 173.52pp），另有 48 图未下载（51 条）——修复并下载后 3,164 条候选全部算出 pp，all 3,087→3,164，official 1,313→1,315，官方 best 200 本地覆盖 200/200；④ DA 等不计 pp 成绩只在「包含全部成绩」显示（Stark Raving Mad 即 DA+AL）；⑤ Realm 只有本机 lazer 成绩，其它 player 只有零星记录；
- **stable 支持（2026-12-26）**：`scripts/import_lazer.py` 合并读取 `%LOCALAPPDATA%\osu!\scores.db` + `osu!.db`（`app/osu/stable_db.py` 解析；osu!.db 20250107+ 的星数区是 Int-Float 对，10 字节）；stable 成绩走 bridge 的 legacy 路径（`is_legacy=true` + mods 位掩码 + 300/100/50/miss + total_score，自动加 CL），并按 username 与 lazer player 匹配、与 lazer 记录合并后统一去重/加权；`top_plays[].platform` 为 stable/lazer，界面在 SR 前显示平台列。
- **界面精简（2026-12-26）**：首页只保留搜索框 + 搜索键 + 下方「分析本地成绩」；顶部搜索栏/演示/本地/主页按钮和功能卡片已移除；结果页右上角 ✕ 返回主页；点 ✕ 后后台任务完成不再强制跳回结果页。
- **统计口径统一 & 平台判定（2026-12-26）**：① 所有 Top100 统计改为 Top200（Mods 分布、Top 200 tags、`accuracy_top200`、三维技能模型、月度 pp、分布与表格）；② 表现分：API/本地统一为 `每图最佳加权和 + bonus` 展示，标题统一「表现分」；统计卡片标题改白色，移除所有右侧等级/来源徽章；③ 删除 API 模式的月度 pp 统计（仅本地显示/计算）；④ API 平台判定：全部成绩 `type=solo_score` 不可用，改用 `legacy_score_id`（非空=stable，空=lazer）；实测 mrekk best 200 中 175 stable + 25 lazer，与「含 CL」集合完全等价（WhiteCat 57=57、Uzsoft 0=0）；CL 仅作字段缺失时的兜底（lazer 手动选 CL 会被 CL 误判，legacy_score_id 不会）。
- **桌面版（2026-12-26）**：PyInstaller onedir 打包为 `dist\osu-insight\osu-insight.exe`（自带 Python、web、self-contained `osu-pp-bridge.exe`、offline_maps/lazer_maps 缓存；约 385 MB，无需安装 Python/.NET）。`run_app.py` 负责资源同步到 `%LOCALAPPDATA%\osu-insight`、启动 uvicorn 并打开浏览器；`--cli import-all/import-lazer` 供冻结环境内部导入；`app/config.py` 支持 `OSU_INSIGHT_HOME` 与 `settings.json`（首次引导写入 API 凭据）；`app/setup.py` 提供 `/api/v1/setup`、`/api/v1/setup/api`（验证后再保存）、`/api/v1/setup/onboarded`；前端首次启动自动弹出「首次使用引导」，右上角新增「设置」。首次本地分析支持 `/api/v1/local/import` 扫描 Realm 全部玩家；本地 banner 的计分/不计改为随口径：official `计分=scored_count(1,318) · (total−scored)=2,010 不计`，all `计分 3,221 · 107 不计`。
- **原生桌面窗口（2B，2026-12-27）**：新增 `desktop/`（PySide6/Qt Widgets：主窗口、Top 200 表、雷达/柱状/折线/分布图、模组 ✓/✗ 筛选弹窗 + 平台选择、首次使用引导，全部 QPainter 原生绘制，无 HTML/WebView）。默认 `run_app.py` 启动 Qt 窗口，经 `app/local_api.py` 进程内调用 `app/services.py` + `app/jobs.py`（`analyze_process` / `run_local_import` 被 FastAPI 与桌面端共用），**不启动 HTTP 服务/端口/浏览器**；FastAPI + `web/` 保留为 `--web` 可选回退。打包改为 PySide6 窗口化（console=False，日志写 `logs/app.log`），EXE 约 480 MB；`--qt-selftest <dir>` 供离屏自检。
- **主题与多语言（2026-12-27）**：`desktop/theme.py` 改为 `PALETTES`（dark/light）+ `set_theme()` + 动态 `qss()`；`desktop/i18n.py` 提供 `t()`/`t_dynamic()`（英文表 + 后端消息正则；繁體由字符表 + 詞彙表转换，`desktop/i18n_tw.py` 由开发脚本生成、运行时不依赖 zhconv）；`desktop/main_window.py` 标题右侧新增浅色/深色与语言（简体中文/繁體中文/English）按钮，切换时重建界面并保留页面/数据/筛选/排序/正在运行的任务；偏好写入 `settings.json` 的 `theme`/`language`。浏览器回退（`--web`）未做主题/多语言。
- **UI 对齐 HTML 版 + 数据修正（2026-12-27）**：`desktop/theme.py` 调色板取自 `web/style.css`（颜色、字号/粗体、圆角、徽章、蓝色本地横幅、胶囊、图表配色、背景柔光）；本地成绩隐藏「排名走势」；`app/analysis/monthly.py` 月度 Top200 加上 bonus pp；三维模型当时一度按占比归一化到总 pp（后续按用户要求撤回，见下一条）；分布图中位数虚线旁标注数值。网页版同步了这些数据/逻辑修正。
- **ACC/BONUS 拆分与 Top 200 新列（2026-12-27）**：按用户要求撤回上一版「三轴归一化到总 pp」；雷达图恢复纯 Aim/Speed/Reading 分量，ACC PP（官方 `pp_accuracy` 加权）与 BONUS 两行单列在下方、不进三元图；面板补充官方总 pp 公式 `Norm(1.1, Aim/Speed/Accuracy/Reading) × 1.12`（所以单项不严格相加）。`tools/osu-pp-bridge` 新增 `pp_fc`：保持当前 accuracy、miss=0、max_combo=谱面最大连击，用官方引擎重算；本地导入/API 分量采集/features/pipeline 均带 `pp_accuracy` 与 `pp_fc`；Top 200 主表新增 `Acc pp`、`IF FC 总 pp` 两列，miss>0 红/粗、miss=0 普通色；修复 `build_bundle` 中同一 `(beatmap, mods)` 多次尝试共用 `attributes` 导致 `pp_accuracy/pp_fc` 串行的问题（改为每条成绩保存），并修复 QSS 覆盖单元格前景色导致 Miss 不红；表格下方补官方公式注脚。`pp_fc` 已核对 = 直接把该成绩 miss 置 0、max_combo 补满、保持当前 accuracy 后交给官方引擎得到的总 pp。测试 95 个。
- **交互/性能优化（2026-12-27）**：本地入口加缓存（payload 比 Realm/stable 新则直接显示；过期或点 ↻ 才重导入）；所有 subprocess 加 `CREATE_NO_WINDOW`，消除终端闪窗；主题切换改为原地换样式 + 只重绘当前页（不重建窗口），统计范围/玩家切换禁用中间重绘，语言重建也包在 updates 关闭内；Top 200 的平台/Mods 胶囊改用 `QStyledItemDelegate`（去掉每行 4 个 holder/pill 控件），渲染 0.65s→0.25s、主题切换 1.5s→0.54s、统计范围切换 0.65s→0.25s；Mods 列 80→100px（筛选表 112px）；主页搜索框上方副标题整行居中。后续追加：SR 列 52→72px 并按官方星数光谱绘制圆角实心气泡；文字按当前官方 ForStarDifficultyText（<6.5★ 黑色 75%、6.5–<9★ #ffd966、≥9★ 从 #f6f05c 到 #6563de 的渐变，9.1★ 起已走渐变）；Top 200 行高 46→80px、谱面信息自动换行。API 模式：星数/PP 分布只显示 Top 200 单栏（本地仍为全部+Top200 两栏）；排名走势按日期从旧到新（90 天，rank_history_dates；旧缓存按 generated_at 派生）；玩家头像从 avatar_url 异步下载并缓存到 data/avatars，失败回退首字母。测试 99 个。再追加：Mods 分布忽略 CL（组合 HDCL→HD、仅 CL→NM 合并；单模组拆分不统计 CL；旧缓存显示时同样合并）；Top 200 tags 改为按全部 Top200 图作分母、每图每 tag 只计一次（旧缓存按 count/tag_total 重算显示），示例 3 图（tag1 / tag1+tag2 / 空）得到 tag1 2/3、tag2 1/3；Top 200 Combo 列 80→96px（其余列微调），可显示 xxxx/xxxx。再追加：tags 缓存补全——API/本地 Top200 缺失的 beatmapset 自动调用 /beatmapsets/{id} 补 related_tags（缓存 73→716 个；Uzsoft API 带 tag 图 120→189、本地 121→184；本机其他 API 玩家 mrekk 200/200、Akolibed 200/200、4k110sh1 199/200）；读取结果时按当前缓存重算 tags；prepare_home 启动时把种子 tags 合并进现有缓存；首次补全按 API 限制约 1 req/s（进度显示补全 x/y），之后共享缓存；测试 102 个。再追加：API 首次分析在官方 bridge 可用时跳过逐张 `/beatmaps/{id}/attributes`（Top 200 最多 200 次），从 bridge 同一次 pp 分量结果回填 stars/aim/speed/reading/flashlight/slider_factor/max_combo；mrekk 缓存热时读取→分析完成实测 22.3s（取数 10.9s + bridge 9.3s）；排名走势悬停排名显示为整数。
- 顶部大号 pp 与 `表现分` 卡片都显示**含 bonus 的估算总分**（API 与本地同格式），灰色注释写成 `加权和 + bonus X = 总分`；
- 昵称右侧 **↻ 刷新**：API/演示重跑分析；本地后台重跑 `import_all_players.py --offline --player <id>`（本机约 25 秒）；
- 总 pp 左侧 **「筛选模组」**（粉底黑字，模组简写后显示官方模组图标，`DT(NC)` 显示 DT+NC 两个图标；图标在 `web/icons/mods/` 离线提供）：每个模组两个框（✓ 只统计包含 / ✗ 只统计不包含，互斥；都不选=都可以；全部不选=全部成绩）；`DT`/`NC` 合并为 `DT(NC)`，`CL` 为单独模组；点「筛选」再选平台（仅 stable / 仅 lazer / 全部）；从完整成绩集筛选后按每图最佳全部参与 0.95^i 加权 + bonus，输出表现分与前 200 条（带平台列）；API 无模组条件 + 全部平台时结果等于官方 pp（bonus 反推）；本地用 `plays_*.json` 全量索引，API 用 best 200 索引；
- 星数分布和 PP 分布都拆成左右两栏：全部成绩 / Top 200；24 bin 分布曲线，横轴 6 刻度，纵轴为占比 %；橙色虚线标中位数、粉色圆点标峰值（含横纵坐标），悬停显示 x/y 数值；
- Mods 分布独占一行、左右两栏：组合统计（`HDDTALDA`）+ 单模组拆分（HD / DT / AL / DA 各计一次，`NC` 并入 `DT(NC)`，占比可超过 100%）；
- banner 右侧 **“仅官方计分 / 包含全部成绩”** 切换；
- banner 内 **player 下拉框**（4 个有可分析成绩）；
- Top Plays 新增 **计分**（官方/不计 + 原因）、**API pp**、**引擎 pp**、**Δ**；
- 表头可排序（SR / Acc / API pp / 引擎 pp / Miss / 日期）；
- `GET /api/v1/local?player=<id>&mode=official|all`。

**API 真实账号对账：**

- `scripts/reconcile_api.py --player <name>`：
  - OAuth client_credentials 拉 API top100；
  - 离线图库解析谱面；
  - bridge 用 API 的 mods / statistics / accuracy / max_combo 重算；
  - 对比 API `pp`，输出 `data/api_reconcile_<id>.json`；
- legacy score 自动加 `ModClassic`；
- API lazer `statistics` 是 `great/ok/meh/miss`，legacy 是 `count_*`；`parse_score` 两者兼容，UI Miss 不再为 0；
- API score `accuracy` 是 0..1，进入 pipeline 前统一 ×100；Top100 显示与本地一致；
- 公开成绩 fixture（2 条）验证：**2/2 matched，median |Δ| 0.00**；
- 本机 live（Uzsoft top100）：**100/100 matched，100 条 ≤0.1 pp，median 0.00，max 0.01**；
- 官方总分公式（源码 `osu-queue-score-statistics/UserTotalPerformanceAggregateHelper`）：
  `SELECT beatmap_id, pp, accuracy ... WHERE pp IS NOT NULL AND preserve=1 AND ranked=1 ORDER BY pp DESC LIMIT 1000`
  → 按 beatmap 取 max → 每图最佳成绩**全部**参与 `0.95^i` 加权（无 100 条截断）→ `+ 416.6667 × (1 - 0.995^N)`，N = 查询到的成绩数（≤1000）；
- 旧实现两个错误：bonus 用 `0.9994^playcount`（系数与 N 都错）、加权只取前 100 条；修正后 Uzsoft 本地 1,946 + 379(N=477) = 2,324，与官方 2,344.67 的剩余差 20.5 pp 全部来自本地成绩不完整（477 图 vs 账号约 601 图）；
- API 采集已扩展到 **best 最多 200**（官方单人上限实测，不含 recent 最近游玩）；模组筛选在 API 侧从 200 条里挑，而不是 100 条；
- 应用 API 模式不再依赖报告：分析 job 自动调用官方 bridge 计算 Top100 的 Aim/Speed/Reading 分量；首次缺图**并发下载**（默认 6 路，`OSU_INSIGHT_MAP_WORKERS` 可调），之后缓存；`api_reconcile` 报告仅用于可选 Δ 对账。
  - 本机实测：串行 ~3.1 s/张，6 路并发 **~0.52 s/张**；12 路无额外收益。

![API 模式三维技能模型](screenshot-api-reconcile.png)

**验证：**

- 官方口径 6 条公开成绩页对账：**0.00 ~ -0.01 pp**；
- 本地 Top play 125.28 pp（NC+HD+AL）；
- 包含全部成绩时 Top play 166.23 pp（custom rate DT 1.1，`不计`）。

![官方计分模式](screenshot-local.png)

![包含全部成绩](screenshot-local-all.png)

**仍未做：**

- stable `Scores.db` 的端到端导入；
- 把本地模式并入账号历史/趋势；
- 对账报告的逐条明细 UI（目前面板显示汇总，逐条 Δ 在 Top Plays 和 JSON 中）。

---

## 参考

- ppy/osu：<https://github.com/ppy/osu>（MIT）
- `OsuPerformanceCalculator`：<https://github.com/ppy/osu/blob/master/osu.Game.Rulesets.Osu/Difficulty/OsuPerformanceCalculator.cs>
- `StandardisedScoreMigrationTools`：<https://github.com/ppy/osu/blob/master/osu.Game/Database/StandardisedScoreMigrationTools.cs>
- `LegacyScoreDecoder`：<https://github.com/ppy/osu/blob/master/osu.Game/Scoring/Legacy/LegacyScoreDecoder.cs>
- osu-tools：<https://github.com/ppy/osu-tools>（MIT，.NET 10）
- `PerformanceCalculator`：<https://github.com/ppy/osu-tools/tree/master/PerformanceCalculator>
- `ppy.osu.Game` NuGet：<https://www.nuget.org/packages/ppy.osu.Game>
- 线上成绩处理：<https://github.com/ppy/osu-queue-score-statistics>
- 2026-07-03 pp/SR 更新：<https://osu.ppy.sh/home/news/2026-07-03-performance-points-star-rating-updates>
