"""Tiny i18n layer for the Qt desktop UI.

Keys are the Simplified-Chinese source strings (so zh_CN needs no table).
zh_TW uses a generated per-string table + a character-map fallback; English uses
an explicit table plus regex patterns for backend-generated messages with
numbers (warnings, job progress, errors).

The tables in ``i18n_tw.py`` are generated at development time (see
``scripts/generate_i18n_tw.py``); no third-party translator is needed at runtime.
"""

from __future__ import annotations

import re
from typing import Any

LANGUAGES: list[tuple[str, str]] = [
    ("system", "跟随系统"),
    ("zh_CN", "简体中文"),
    ("zh_TW", "繁體中文"),
    ("en", "English"),
]
_LANGUAGE_CODES = {code for code, _ in LANGUAGES}
_current = "zh_CN"

try:  # generated character map (safe import at runtime)
    from desktop.i18n_tw import TW_CHAR_MAP as _TW_CHAR_MAP
except Exception:  # pragma: no cover - fallback when table is missing
    _TW_CHAR_MAP = {}

# Common Taiwan wording preferences applied before the character map.
_TW_PHRASES = {
    "配置文件": "設定檔",
    "设置": "設定",
    "只读": "唯讀",
    "运行": "執行",
    "配置": "設定",
    "默认": "預設",
    "网络": "網路",
    "数据": "資料",
    "信息": "資訊",
    "文件": "檔案",
    "软件": "軟體",
    "服务器": "伺服器",
    "加载": "載入",
    "视频": "影片",
    "保存": "儲存",
    "全局": "全域",
    "在线": "線上",
    "本地": "本機",
    "账号": "帳號",
}

# ---------------------------------------------------------------------------
# English table for static UI strings (keys = zh_CN source strings)
# ---------------------------------------------------------------------------
EN: dict[str, str] = {
    "搜索谱面或 Mods": "Search maps or mods",
    "已计算技能分量的成绩数 / 本次已载入的成绩数": "Scores with skill components / scores loaded",
    "已读取标签的谱面集 / 全部谱面集": "Beatmap sets checked for tags / all beatmap sets",
    "读取本地成绩": "Loading local scores",
    "正在读取本地数据库…": "Reading the local database…",
    "正在合并 stable 成绩…": "Merging stable scores…",
    "正在生成本地分析…": "Analyzing local scores…",
    "正在核对公开成绩…": "Checking public scores…",
    "正在保存本地结果…": "Saving local results…",
    "正在整理本地谱面…": "Preparing local beatmaps…",
    "lazer 原始记录 · 重算中": "lazer scores · Recalculating",
    "上次结果 · 更新中": "Previous result · Updating",
    "实时预览": "Live preview",
    "最佳成绩": "Best scores",
    "正在更新分析": "Updating analysis",
    "已载入的成绩": "Loaded scores",
    "正在读取最佳成绩…": "Fetching best scores…",
    "正在读取标签…": "Fetching tags…",
    "谱面标签": "Beatmap tags",
    "正在补全谱面标签": "Finishing beatmap tags",
    "跟随系统": "System default",
    "Top 200 谱面标签": "Top 200 beatmap tags",
    "Top 200 成绩玩家标签统计": "Top 200 score player tag stats",
    "共 {total} 张谱面，{tagged} 张有标签。占比按有标签的谱面计算。悬停查看原文和含义。": "{tagged} of {total} maps have tags. Shares use tagged maps. Hover over a tag for its meaning.",
    "共 {total} 张谱面，{tagged} 张有标签。占比按全部谱面计算。悬停查看原文和含义。": "{tagged} of {total} maps have tags. Shares use all maps. Hover over a tag for its meaning.",
    "正在生成前 20 张速览 · {i}/{n} 人": "Previewing top 20 · {i}/{n} players",
    "谱面 {done}/{total}": "Beatmaps {done}/{total}",
    "找到 {n} 位候选": "{n} candidates",
    "前 20 张速览": "Top 20 preview",
    "相近排名": "Nearby ranks",
    "全球 #{rank}": "Global #{rank}",
    "本机还没有同水平样本，尚未联网查找。": "No peers cached. Online search has not started.",
    "本机有 {n} 位可比玩家，至少需要 3 位才能显示分布。": "{n} peers cached. At least 3 are needed for a distribution.",
    "联网查找同水平玩家": "Find peers online",
    "优先取全球名次最接近的 100 人，名次差不超过 1%。": "Pick up to 100 nearby players within 1% of your global rank. ",
    "先用每人前 20 张谱面速览，再补全成绩。会下载缺失谱面，可随时停止。": "Preview the top 20 per player while full results load. Missing maps are downloaded. Stop at any time.",
    "可查榜单内暂未找到相近名次。": "No nearby ranks found on the available leaderboards.",
    "已查到 {n} 位候选，{valid} 位达到统计要求，至少需要 3 位。": "{valid} of {n} candidates qualify. At least 3 are needed.",
    "每人至少需要 20 条可计算成绩，分量覆盖率不低于 80%。": "Each player needs at least 20 scores with 80% component coverage. ",
    "当前按每人前 20 张谱面比较。": "Comparing each player’s top 20 maps. ",
    "全球前后 50 名内有 {n} 人，其余样本的全球名次差不超过 1%。": "{n} within 50 places. All other global ranks are within 1%.",
    "样本地区 {regions}": "Sample regions · {regions}",
    "已查地区榜 {regions}": "Boards checked · {regions}",
    "候选玩家的成绩未能完整读取，请检查网络后重试。": "Could not load all candidate scores. Check your connection and try again.",
    "继续计算": "Continue",
    "已停止，保留当前速览。": "Stopped. The preview is still available.",
    # Profile overview and comparisons
    "更新样本": "Refresh sample",
    "玩家": "Player",
    "成绩数": "Plays",
    "来源": "Source",
    "点玩家名可直接比较。": "Select a name to compare.",
    "{n} 人": "{n} players",
    "中位数": "Median",
    "中间 50%": "Middle 50%",
    "从 {region} 区补充": "{region} board",
    "从最低到最高，按四分位数排列": "Minimum, lower quartile, median, upper quartile and maximum",
    "停止计算": "Stop",
    "全球 #{low}–#{high} · {n}/{total} 人": "Global #{low}–#{high} · {n}/{total} players",
    "占比只反映技能构成。": " Shares describe composition only.",
    "可以先分析排名相邻的玩家，或切换到指定玩家。": "Analyze players ranked nearby or select a player.",
    "圆点是本人，竖线是中位数，色带表示中间 50% 的玩家。": "The dot marks your value, the line the median and the band the middle 50%.",
    "展开": "Expand",
    "已找到 {n} 位邻近玩家，至少需要 3 位才能显示分布。": "Found {n} nearby players. The distribution needs at least 3.",
    "技能对比": "Comparison",
    "按分析时的全球排名选取，排除本人。至少 20 条成绩，分量覆盖率不低于 80%。": "Peers use global rank at analysis time, excluding you. Each needs at least 20 plays with 80% component coverage.",
    "排名邻近玩家的分布": "Peer distribution",
    "暂无全球排名，可以切换到指定玩家。": "No global rank. Select a player to compare.",
    "最多读取 100 人的公开成绩并下载缺失谱面。首次计算耗时较长，可随时停止并保留进度。": "Loads up to 100 players’ public scores and missing maps. The first run can take a while. Stop at any time to keep completed players.",
    "本地成绩没有全球排名，可用玩家 ID 联网匹配。": "No global rank in this import. Look it up by player ID online.",
    "查询排名并比较": "Look up rank & compare",
    "样本较少，仅供参考。": " Small sample.",
    "正在查找全球排名相邻的玩家…": "Looking up nearby global ranks…",
    "正在读取玩家资料…": "Loading player…",
    "联网会下载缺失谱面，可随时停止。": " Fetching peers downloads missing maps. Stop at any time.",
    "超出可查询的排行榜范围，只统计已有分析。": "Outside the public ranking range. Using saved profiles only.",
    "高于人数": "Above",
    "12 个月": "12 mo",
    "6 个月": "6 mo",
    "30 天": "30 d",
    "90 天": "90 d",
    "Top 20 平均 SR": "Top 20 avg. SR",
    "彩条为当前玩家，灰条为参考。差值为当前玩家减去参考，占比只反映个人构成。": "Color shows the current player, grey the reference. Differences are player minus reference. Shares describe composition.",
    "代表成绩": "Highlights",
    "全球排名走势": "Global rank",
    "全部 {n} 条  ›": "All {n} plays  ›",
    "分析已更新，请刷新当前玩家后再比较。": "The analysis changed. Refresh this player before comparing.",
    "分量差": "Difference",
    "加权 pp": "Weighted pp",
    "加权成绩": "Weighted scores",
    "占比": "Share",
    "可选择已有分析，也可输入其他玩家。": "Choose a saved analysis or enter a player.",
    "合成示例": "Simulated data",
    "同水平": "Peers",
    "在 Top 200 中查看": "Show in Top 200",
    "在线对比需要先绑定 osu! API。": "Connect the osu! API for online comparisons.",
    "地区排名": "Country rank",
    "对比未完成，请重试。": "Comparison failed. Try again.",
    "已停止对比。": "Comparison stopped.",
    "已分析的玩家": "Saved players",
    "当前玩家 / 参考": "Player / Reference",
    "技能构成": "Skill mix",
    "技能详情  ›": "Breakdown  ›",
    "指定玩家": "Player",
    "按 {n} 条最佳成绩加权。三项占比不含准确率和奖励，分量相加不等于总 pp。": "Weighted across {n} top plays. Shares exclude accuracy and bonus. Components do not add up to total pp.",
    "按每图最佳成绩加权。分量 pp 受样本量影响，不含准确率与奖励。": "Weighted best per beatmap. Component pp depends on sample size and excludes accuracy and bonus.",
    "无法读取在线成绩，请检查网络后再试。": "Could not load online scores. Check your connection and retry.",
    "更多 ▼": "More ▼",
    "更新对方成绩": "Refresh reference",
    "最佳成绩 pp 分布": "Top plays by pp",
    "未找到 pp 引擎，请检查安装文件。": "The pp engine is missing. Check your installation.",
    "未找到该玩家，或对方的成绩不可见。": "The player or their scores are unavailable.",
    "本人": "Self",
    "样本详情": "Sample details",
    "正在计算技能分量  {i} / {n}": "Calculating skill components  {i} / {n}",
    "正在读取对比数据…": "Loading comparison…",
    "每张谱面取最高 pp": "Best pp per beatmap",
    "比较": "Compare",
    "没有可比较的技能分量，请检查谱面和 pp 引擎。": "No comparable components. Check your beatmaps and pp engine.",
    "演示数据": "Demo",
    "演示模式下请选择示例玩家。分析真实玩家后可以查询其他账号。": "Choose a sample in demo mode. Open a real profile to compare real accounts.",
    "差值（百分点）": "Diff. (pct. points)",
    "瞄准": "Aim",
    "联网查询": "Look up online",
    "联网补充样本": "Find peers online",
    "请输入用户名、数字 ID 或 osu! 主页链接。": "Enter a username, numeric ID or osu! profile URL.",
    "请选择同一计分范围内已分析的本地玩家。": "Choose a local player with the same scoring scope.",
    "读图": "Reading",
    "还没有这位玩家的分析。": "No saved analysis for this player.",
    "这是当前玩家，请选择其他人。": "That is the current player. Choose someone else.",
    "选择一个示例玩家查看两人差异。": "Choose a sample player to compare.",
    "选择示例玩家": "Sample player",
    "速度": "Speed",
    "隐藏详情": "Hide details",
    # Search, navigation and filters
    "概览": "Overview",
    "三维技能": "Skills",
    "趋势": "Trend",
    "分布": "Distributions",
    "筛选结果": "Filtered",
    "全部列": "All columns",
    "精简列": "Compact",
    "显示或隐藏各项 pp 和 IF FC": "Show or hide pp components and IF FC",
    "真实谱面 · 合成成绩": "Real beatmaps · Synthetic scores",
    "演示": "Demo",
    "国家": "Country",
    "每图最佳加权平均": "Weighted map bests",
    "玩家资料页": "Player profile",
    "重算 pp": "Recomputed pp",
    "筛选成绩": "Filter scores",
    "按 {n} 条最佳成绩加权，偏向 {dominant}。ACC PP 和 BONUS 单列。": "Weighted across {n} best scores. Strongest axis: {dominant}. ACC PP and BONUS are separate.",
    "lazer {lazer} + stable {stable} · 计分 {scored} · {not_counted} 不计": "lazer {lazer} + stable {stable} · {scored} counted · {not_counted} excluded",
    "版本 {version} · 算法 {epoch} · 限流 {rate}/min\n配置文件 {settings}": "Version {version} · Algorithm {epoch} · Rate limit {rate}/min\nSettings file {settings}",
    "评分": "Grade",
    "搜索玩家": "Search players",
    "搜索谱面、曲师、难度或 Mods": "Find map, artist, difficulty or mods",
    "搜索谱面、曲师或难度名": "Find map, artist or difficulty",
    "用户名、玩家 ID 或 osu! 主页链接": "Username, player ID or osu! profile link",
    "请输入用户名、数字 ID 或 osu! 玩家主页链接。": "Enter a username, numeric ID or osu! profile link.",
    "查看 Top 200、pp 构成和技能分布": "Explore top plays, pp breakdown and skill distribution",
    "查看演示": "Try a demo",
    "用合成成绩体验分析，无需配置 API": "Try synthetic scores without setting up the API",
    "读取 lazer，合并同名玩家的 stable 成绩": "Read lazer scores and merge stable scores for the same username",
    "在线搜索需要绑定 osu! API。本地分析和演示可直接使用。": "Online search needs an osu! API connection. Local scores and the demo work without one.",
    "已绑定 osu! API，可直接搜索玩家。": "Connected to the osu! API. Search for any player.",
    "绑定 API": "Connect API",
    "绑定并继续": "Connect and search",
    "搜索这位玩家需要先绑定 osu! API。": "Connect the osu! API to search for this player.",
    "继续查看 {user}": "Resume {user}",
    "后台运行": "Run in background",
    "返回主页后任务会继续，可随时查看进度。": "Go home and check the progress there while this runs.",
    "查看结果": "View result",
    "查看进度": "View progress",
    "暂时无法读取进度。重试会重新连接已有任务。": "Could not read progress. Retry to reconnect to the existing job.",
    "暂时无法读取进度，正在重连…": "Could not read progress. Reconnecting…",
    "查看错误": "View error",
    "未能完成分析": "Could not complete analysis",
    "错误详情": "Error details",
    "请展开错误详情，检查数据后重试。": "Open the error details, check the data and retry.",
    "无法读取 lazer 成绩。请检查游戏目录和 pp 引擎版本。": "Could not read lazer scores. Check the game folder and pp engine version.",
    "无法复制成绩库。请先退出 osu!lazer，再重试。": "Could not copy the scores database. Close osu!lazer and retry.",
    "磁盘空间不足。请清理空间后重试。": "Free up disk space, then retry.",
    "没有找到对应玩家。请确认登录过 osu!lazer，并检查所选目录。": "Player not found. Sign in to osu!lazer and check the selected folder.",
    "本地成绩导入失败。请检查游戏目录与 pp 引擎，或展开详情查看日志。": "Local import failed. Check the game folder and pp engine, or expand the log below.",
    "查看设置": "Open settings",
    "查看上次结果": "Open saved results",
    "返回结果": "Back to results",
    "未找到 client.realm。请在设置里选择 lazer 数据目录，或先登录 osu!lazer 并游玩。": "No client.realm found. Pick the lazer data folder in Settings, or sign in and play in osu!lazer.",
    "更换凭据": "Change credentials",
    "收起": "Collapse",
    "选择目录": "Browse",
    "选择 {kind} 目录": "Select the {kind} folder",
    "恢复默认": "Use default",
    "由环境变量指定": "Set by environment",
    "请在本地分析结束后更改目录。": "Wait for local analysis to finish before changing folders.",
    "该目录中没有 client.realm，请选择 lazer 数据目录。": "No client.realm here. Select the lazer data folder.",
    "该目录中没有 scores.db，请选择 stable 游戏目录。": "No scores.db here. Select the stable game folder.",
    "已保存目录，下次分析时会重新识别本地玩家。": "Folder saved. The next analysis will rescan local players.",
    "未找到官方 pp 引擎。请使用完整桌面包，或先构建 osu-pp-bridge。": "The pp engine is missing. Use the full desktop package or build osu-pp-bridge first.",
    "没有匹配的成绩，请尝试其他关键词。": "No matching scores. Try a different search.",
    "没有符合条件的成绩。请调整模组或平台。": "No scores match. Try changing the mods or platform.",
    "编辑筛选": "Edit filters",
    "应用筛选": "Apply filters",
    "取消": "Cancel",
    "筛选中…": "Filtering…",
    "{n} 项条件": "{n} rules",
    "筛选失败，请重试。{error}": "Filtering failed. Try again. {error}",
    "当前没有可选模组，仍可按平台筛选。": "No mods available. You can still filter by platform.",
    "✓ 必须包含，× 必须排除。不选则不限。DT 与 NC 合并统计。": "Use ✓ to require a mod, × to exclude it, or leave both off to allow either. DT includes NC.",
    # generic / common
    "无数据": "No data",
    "居中": "centered",
    "重试": "Retry",
    "设置": "Settings",
    "返回主页": "Back to home",
    "正在分析…": "Analyzing…",
    "准备中": "Preparing…",
    "出错了": "Something went wrong",
    "请输入 osu! 用户名": "Please enter an osu! username",
    "重新计算各项数据": "Recompute everything",
    "刷新": "Refresh",
    "清除": "Clear",
    "清空": "Clear",
    "筛选": "Filter",
    "筛选模组": "Filter mods",
    "选择成绩平台": "Choose platform",
    "仅 stable": "stable only",
    "仅 lazer": "lazer only",
    "全部": "All",
    "完成": "Done",
    "成绩读取完成": "Scores loaded",
    "汇总成绩与技能分布": "Summarizing scores and skills",
    "保存分析结果": "Saving results",
    "失败": "Failed",
    "排队中": "Queued",
    "开始": "Started",
    "重置": "Reset",
    # topbar
    "浅色": "Light",
    "深色": "Dark",
    "切换到浅色模式": "Switch to light mode",
    "切换到深色模式": "Switch to dark mode",
    "界面语言": "Interface language",
    "绑定 osu! API / 查看本地路径状态": "Bind osu! API / local path status",
    # home
    "OSU! INSIGHT · 玩家成绩查询与分析": "OSU! INSIGHT · PLAYER SCORE ANALYSIS",
    "查询玩家的": "Inspect a player's",
    "成绩与实力": "\u00a0scores & skill",
    "输入 osu! 用户名，拉取官方 best 200，用官方 ppy.osu.Game 引擎重算 pp，"
    "拆解三维技能、Mods、Tags 与分布。": "Enter an osu! username: fetch the official best 200, recompute pp with the official ppy.osu.Game engine, and break down the 3-axis skills, mods, tags and distributions.",
    "输入 osu! 用户名，例如 @mrekk": "osu! username, e.g. @mrekk",
    "搜索": "Search",
    "分析本地成绩": "Analyze local scores",
    "读取本机 lazer（client.realm）与 stable（scores.db）的本地成绩，"
    "合并后按官方规则重算 pp，显示 Top 200 与平台来源。": "Reads your local lazer (client.realm) and stable (scores.db) scores, merges them, recomputes pp with the official rules and shows the Top 200 with platform origin.",
    "本地运行 · 只读公开数据 · 与 osu! / ppy Pty Ltd 无隶属关系": "Runs locally · public data only · not affiliated with osu! / ppy Pty Ltd",
    "osu! insight · local first": "osu! insight · local first",
    "数据来自 osu! API v2 · 估算值均标注可信度": "Data from osu! API v2 · estimates are labelled",
    # dashboard: banners / player / metrics
    "当前为演示数据：真实 .osu 谱面 + 合成成绩 + rosu-pp，不代表任何真实玩家。": "Demo data: real .osu maps + synthetic scores + rosu-pp; not a real player.",
    "本地成绩": "Local scores",
    "仅官方计分": "Official pp only",
    "包含全部成绩": "All scores",
    "本地重算": "Local recompute",
    "无法对账": "Cannot reconcile",
    "官方 pp 已对齐": "Official pp aligned",
    "performance points": "performance points",
    "本地成绩 · {plays} plays": "Local scores · {plays} plays",
    "全球 #{rank} · {country} · {plays} plays": "Global #{rank} · {country} · {plays} plays",
    "全球 #{rank} · {plays} plays": "Global #{rank} · {plays} plays",
    "全球排名": "Global rank",
    "国家 #{rank}": "Country #{rank}",
    "准确率": "Accuracy",
    "游玩次数": "Play count",
    "计分成绩 {n} 条": "{n} scored plays",
    "最高单曲 pp": "Top play pp",
    "Top20 平均 {sr}★": "Top 20 avg {sr}★",
    "表现分": "PP total",
    "最高 SR": "Max SR",
    "有效成绩 {n} 条": "{n} valid scores",
    "资料页 hit_accuracy（官方口径）": "Profile hit_accuracy (official)",
    "每图最佳成绩按 0.95^i 加权平均（与官方总准确率同口径）": "Best score per map, 0.95^i weighted mean (same as official overall accuracy)",
    # skills / mods / tags / charts
    "三维技能模型": "3-axis skill model",
    "Top200 {n} 条 · 0.95^i 加权 · 相对中心 {deltas}（百分点） · 偏向 {dominant}": "Top 200 scores · 0.95^i weighted · offset from center {deltas} (points) · {dominant}-leaning",
    "三维分量数据不可用（缺少 pp 分量）。": "3-axis data unavailable (missing pp components).",
    "按 Top 200 每图最佳成绩的官方 pp 分量（Aim / Speed / Reading），"
    "以 0.95^i 加权后归一化；中心点偏移表示倾向，不是百分位。": "Official pp components (Aim / Speed / Reading) of the best score per map (Top 200), weighted by 0.95^i and normalised; the centre offset shows tendency, not a percentile.",
    "Mods 分布": "Mods distribution",
    "组合统计": "Mod combinations",
    "单模组拆分": "Per-mod breakdown",
    "按有效 Top 200 成绩计数，保留原始组合。": "Counted over valid Top 200 scores, raw combinations kept.",
    "把每个成绩的 mods 拆开统计，例如 ALDA 记为 AL + DA；同一成绩可计入多个模组。": "Splits every score's mods (e.g. ALDA = AL + DA); one score can count in several mods.",
    "Top 200 tags": "Top 200 tags",
    "Top200 {total} 张图 · 有 related_tags {sample} 张；占比按有 tag 的谱面计算，空 tags 不参与。": "Top 200 maps · {sample} have related_tags; shares use tagged maps only (empty tags excluded).",
    "月度 Top200 pp": "Monthly Top 200 pp",
    "每月取截至当月全部成绩，按谱面去重后取 Top200，用 0.95^i 加权求和。": "Each month: all scores up to month end, best per map, Top 200, 0.95^i weighted sum.",
    "排名走势": "Rank history",
    "来自 osu! 资料的 rank_history；越低越好。": "From osu! profile rank_history; lower is better.",
    "来自 osu! 资料的 rank_history，按日期从旧到新排列；越低越好。": "From osu! profile rank_history, sorted oldest to newest by date; lower is better.",
    "按有效 Top 200 成绩计数；CL 已忽略并合并（例如 HDCL → HD、仅 CL 归入 NM）。": "Counted over valid Top 200 scores; CL is ignored and merged (e.g. HDCL → HD, CL-only → NM).",
    "把每个成绩的 mods 拆开统计，例如 ALDA 记为 AL + DA；同一成绩可计入多个模组；CL 不统计。": "Each score's mods are split (ALDA → AL + DA); one score can count for several mods; CL is not counted.",
    "Top200 {total} 张图 · 含 related_tags {tagged} 张；占比 = 含该 tag 的图数 / Top200 总图数（空 tags 计入分母）。": "Top200 {total} maps · {tagged} with related_tags; share = maps with that tag / all Top200 maps (untagged maps count in the denominator).",
    "星数分布": "Star rating distribution",
    "PP 分布": "PP distribution",
    "全部成绩": "All scores",
    "Top 200 成绩": "Top 200 scores",
    "每条成绩按其 mods 下的 SR 计入；纵轴为占比；橙色虚线为中位数，粉色圆点为峰值（标注横纵坐标）。": "Each score counted at its SR with mods; y = share; orange dashed = median, pink dot = peak (labelled).",
    "每条成绩的总 pp；纵轴为占比；橙色虚线为中位数，粉色圆点为峰值（标注横纵坐标）。": "Each score's total pp; y = share; orange dashed = median, pink dot = peak (labelled).",
    # table headers
    "#": "#",
    "谱面": "Beatmap",
    "平台": "Platform",
    "SR": "SR",
    "Mods": "Mods",
    "Acc": "Acc",
    "总 pp": "Total pp",
    "Aim pp": "Aim pp",
    "Speed pp": "Speed pp",
    "Reading pp": "Reading pp",
    "Combo": "Combo",
    "Miss": "Miss",
    "日期": "Date",
    "pp": "pp",
    "权重": "Weight",
    # filter card
    "演示成绩": "demo scores",
    "本地计分成绩": "scored local plays",
    "重新扫描所有玩家…": "Rescan all players…",
    "本地玩家": "Local player",
    "没有对应的本地成绩，请重新分析。": "No matching local scores. Run the analysis again.",
    "本地缓存无法读取，请重试以重新分析。": "Could not read the cache. Retry to recompute local scores.",
    "官方最佳成绩": "official best scores",
    "已缓存的最佳成绩": "cached best scores",
    "基于{scope}，每张谱面只取最高 pp。筛选仅影响本表。": "Best pp per map from {scope}. Filters apply to this table only.",
    "筛选后表现分": "Filtered PP total",
    "加权和（每图最佳）": "Weighted sum (best per map)",
    "{n} 条计入": "{n} counted",
    "匹配成绩": "Matched scores",
    "共 {n} 条": "{n} total",
    "唯一谱面": "Unique maps",
    "去重后": "after dedupe",
    "全部平台": "all platforms",
    "全部计分": "all scored plays",
    "包含 {mods}": "include {mods}",
    "不包含 {mods}": "exclude {mods}",
    "同时满足「{rules}」": "matching {rules}",
    "仅统计{target}的成绩，平台：{platform}{scope}；"
    "每图最佳成绩参与 0.95^i 加权，bonus 按命中唯一谱面数计算（416.6667 × (1 − 0.995^N)）。": "Counting only scores {target}; platform: {platform}{scope}. Best score per map participates in the 0.95^i weighting; bonus uses the matched unique-map count (416.6667 × (1 − 0.995^N)).",
    "（旧缓存只有 Top100；点刷新可采集 best 200）": " (older cache has only Top 100; click refresh to fetch best 200)",
    "（已采集官方 best 200，共 {n} 条；不含最近游玩）": " (official best 200 fetched, {n} scores; recent plays excluded)",
    "含": "Include",
    "不含": "Exclude",
    # reconcile / warnings / footnote
    "API 对账": "API reconciliation",
    "对账成绩": "Reconciled scores",
    "API 成绩": "API scores",
    "≤ 0.1 pp": "≤ 0.1 pp",
    "matched": "matched",
    "中位 |Δ|": "Median |Δ|",
    "最大 |Δ|": "Max |Δ|",
    "数据说明 / 警告": "Notes / warnings",
    "生成于 {generated} · 算法 epoch {epoch} · 引擎 {engine} · 有效成绩 {scores} 条 · 属性覆盖 {coverage}%": "Generated {generated} · algorithm epoch {epoch} · engine {engine} · {scores} valid scores · attributes {coverage}%",
    # mod dialog
    "每个模组有两个框：✓ 只统计包含该模组、× 只统计不包含该模组；两个都不选表示可以包含也可以不包含。"
    "例如 ✓HR + ×DT：统计所有含 HR、不含 DT/NC 的成绩（HRHD、HRFL 等都算）。"
    "全部不选 = 全部成绩。DT 与 NC 合并在 DT(NC)；CL 是单独的模组。": "Each mod has two boxes: ✓ include only scores with that mod, × exclude scores with it; choosing neither means either is fine. Example ✓HR + ×DT: scores with HR and without DT/NC (HRHD, HRFL, …). Nothing selected = all scores. DT and NC share the DT(NC) bucket; CL is a separate mod.",
    "共 {n} 个模组可选：✓ 表示只统计包含、× 表示只统计不包含，两个都不选表示都可以；全部不选 = 全部成绩。": "{n} mods available: ✓ counts scores containing it, × counts scores without it, neither means both allowed; nothing selected = all scores.",
    "只统计包含 {mod} 的成绩": "Only scores containing {mod}",
    "只统计不包含 {mod} 的成绩": "Only scores without {mod}",
    "只统计所选平台的成绩（stable / lazer 按成绩来源区分）。": "Only scores from the selected platform (stable / lazer by score origin).",
    # setup dialog
    "首次使用引导": "First-run setup",
    "osu-insight 可以只分析本地成绩；要搜索任意玩家（API 模式），需要绑定 osu! API 应用。"
    "API 绑定信息只保存在本机。": "osu-insight can analyze local scores only; searching any player (API mode) needs an osu! API application. Credentials stay on this machine.",
    "① 绑定 osu! API（可选，推荐）": "① Bind osu! API (optional, recommended)",
    "② 本地成绩（可选）": "② Local scores (optional)",
    "osu! API": "osu! API",
    "lazer Realm": "lazer Realm",
    "stable scores.db": "stable scores.db",
    "官方 pp 引擎": "Official pp engine",
    "已绑定 — 可以搜索任意玩家": "Bound — you can search any player",
    "未绑定 — 只能分析本地成绩": "Not bound — local scores only",
    "已找到": "Found",
    "未找到": "Not found",
    "未找到（{path}）": "Not found ({path})",
    "，Songs 目录存在": ", Songs folder exists",
    "OK": "OK",
    "未就绪": "Not ready",
    "就绪": "Ready",
    "不可用": "Unavailable",
    "版本 {version} · 数据目录 {home}{desktop} · 配置文件 {settings}": "Version {version} · data folder {home}{desktop} · settings {settings}",
    " · 桌面版": " · desktop build",
    "Client ID": "Client ID",
    "Client Secret": "Client Secret",
    "例如 12345": "e.g. 12345",
    "粘贴 Client Secret": "Paste Client Secret",
    "保存并测试": "Save and test",
    "在线玩家搜索": "Online player search",
    "已绑定": "Connected",
    "未绑定": "Disconnected",
    "凭据仅保存在本机。分析本地成绩和查看演示无需绑定 API。": "Credentials stay on this computer. Local analysis and the demo work without an API connection.",
    "重新检测": "Check again",
    "从 lazer 识别玩家，合并同名的 stable 成绩。缺失的谱面需要联网下载。": "Players are discovered in lazer. Matching stable scores are merged. Missing maps require internet access.",
    "关闭": "Close",
    "版本 {version} · 配置文件 {settings}": "Version {version} · Settings file {settings}",
    "Client ID 只能包含数字。": "Client ID must contain digits only.",
    "验证中…": "Verifying…",
    "稍后设置": "Set up later",
    "请填写 Client ID 和 Client Secret": "Please fill in Client ID and Client Secret.",
    "正在向 osu! API 验证凭据…": "Verifying credentials with the osu! API…",
    "✓ API 绑定成功，现在可以搜索任意玩家了。": "✓ API bound. You can now search any player.",
    "绑定失败：{error}": "Binding failed: {error}",
    "无法保存设置：{exc}": "Could not save settings: {exc}",
    "首次分析本地成绩时会读取上面的 lazer Realm / stable scores.db；缺失的谱面会自动下载并缓存（需要联网）。"
    "使用 stable 成绩时请先打开过 osu!stable 并登录。": "The first local analysis reads the lazer Realm / stable scores.db shown above; missing beatmaps are downloaded and cached automatically (needs internet). Log in to osu!stable at least once to use stable scores.",
    "1. 登录 osu! 官网，打开 <a href='https://osu.ppy.sh/home/account/edit#new-oauth-application' "
    "style='color:{pink}'>账号设置 → OAuth 应用 → New OAuth Application</a>。<br>"
    "2. 名称任意（如 osu-insight），回调地址可填 "
    "<code style='color:{text}'>http://127.0.0.1:8000/callback</code>，不需要额外权限。<br>"
    "3. 创建后复制 <b>Client ID</b> 与 <b>Client Secret</b> 填入下面，点「保存并测试」。": "1. Sign in to osu.ppy.sh and open <a href='https://osu.ppy.sh/home/account/edit#new-oauth-application' style='color:{pink}'>Account settings → OAuth applications → New OAuth Application</a>.<br>2. Name it anything (e.g. osu-insight); callback can be <code style='color:{text}'>http://127.0.0.1:8000/callback</code>; no extra permissions are required.<br>3. Copy the <b>Client ID</b> and <b>Client Secret</b> into the fields below and click Save &amp; test.",
    # dynamic/backend messages (exact)
    "未配置 osu! API 凭据：点右上角「设置」绑定 API，或先分析本地成绩。": "osu! API credentials are not configured: use Settings at the top right, or analyze local scores first.",
    "未配置 osu! API 凭据。请先点右上角「设置」绑定 API，或分析本地成绩。": "osu! API credentials are not configured. Use Settings at the top right to bind the API, or analyze local scores first.",
    "任务不存在": "Job not found",
    "任务失败": "Job failed",
    "没有找到本地 lazer 玩家：请确认已登录过 osu!lazer。": "No local lazer players found — make sure you have logged in to osu!lazer.",
    "正在分析玩家…": "Analyzing player…",
    "正在合并本地成绩…": "Merging local scores…",
    "正在扫描本地成绩（lazer + stable）…": "Scanning local scores (lazer + stable)…",
    "正在重算本地成绩…": "Recomputing local scores…",
    "读取 Realm": "Reading lazer Realm",
    "官方引擎重算（可能需要 1-2 分钟）": "Official engine recompute (may take 1–2 minutes)",
    "计算官方 pp 分量（首次可能下载谱面）": "Computing official pp components (maps may download on first run)",
    "官方 pp 分量完成": "Official pp components done",
    "读取玩家资料": "Fetching player profile",
    "读取成绩（best 最多 200，不含 recent）": "Fetching best 200 scores (recent excluded)",
    "读取难度属性（按 谱面 × mods 缓存）": "Fetching difficulty attributes (cached per map × mods)",
    "写入数据库": "Saving to database",
    "无法解析玩家 id": "Could not resolve player id",
    "该玩家没有可用的 best 成绩（可能未上传成绩或处于 restricted 状态）。": "This player has no usable best scores (none uploaded or account restricted).",
    "API 绑定成功": "API bound",
    "还没有分析结果，请先调用 analyze": "No analysis yet — run an analysis first.",
    "mode 必须是 official 或 all": "mode must be official or all",
    "player 必须是数字 user id": "player must be a numeric user id",
    "还没有本地分析结果。先运行：python scripts/import_all_players.py": "No local analysis yet. Run: python scripts/import_all_players.py",
    "还没有本地玩家信息": "No local player info yet.",
    "还没有对账报告。先运行：python scripts/reconcile_api.py --player <name>": "No reconciliation report yet. Run: python scripts/reconcile_api.py --player <name>",
    "官方引擎不可用，API 三维技能模型不可用。": "Official engine unavailable; API skill model disabled.",
    "没有可解析的谱面，API 三维技能模型不可用。": "No beatmaps could be parsed; API skill model disabled.",
    "官方 pp 分量计算没有输出 JSON。": "Official pp components produced no JSON.",
    "当前是演示数据：真实 .osu 谱面 + 合成成绩 + rosu-pp，不代表任何真实玩家。": "Demo data: real .osu maps + synthetic scores + rosu-pp; not a real player.",
    "AI 瞄准": "Aim",
    " 名": " places",
    "API 已配置": "API configured",
    "API 未配置": "API not configured",
    "加载中…": "Loading…",
    "算法 {epoch} · 限流 {rate}/min · {state}": "Algorithm {epoch} · rate limit {rate}/min · {state}",
    "bonus {bonus}（N≈{n}，按官方总分反推）": "bonus {bonus} (N≈{n}, derived from official pp)",
    "bonus {bonus}（按官方总分反推）": "bonus {bonus} (derived from official pp)",
    "lazer {lazer} + stable {stable} · 计分 {scored} · {not_counted} 不计 · {mode} · {engine}": "lazer {lazer} + stable {stable} · {scored} scored · {not_counted} not counted · {mode} · {engine}",
    "仅 lazer（{n}）": "lazer only ({n})",
    "仅 stable（{n}）": "stable only ({n})",
    "全部（{n}）": "All ({n})",
    "{a}–{b}{unit} · {share}%（{n} 条）": "{a}–{b}{unit} · {share}% ({n} scores)",
    "{user} · {count} 条 API 成绩 · {generated} · 引擎 pp 已叠加到 Top Plays": "{user} · {count} API scores · {generated} · engine pp overlaid on Top Plays",
    "osu-insight 出错": "osu-insight error",
    "osu-insight 启动失败": "osu-insight failed to start",
    "\n\n详情见 logs/app.log": "\n\nSee logs/app.log for details.",
    "\n\n详情见数据目录下的 logs/app.log。": "\n\nSee logs/app.log in the data folder for details.",
    "对账偏差 Δ{delta}%": "Reconcile Δ{delta}%",
    "career.pp 是这些本地成绩按官网规则重算的结果，不是账号官方总分。": "career.pp is recomputed from these local scores with the official rules; it is not the account's official total pp.",
    "stable 读取失败：": "stable read failed: ",
    "stable 有 ": "stable has ",
    " 条成绩找不到本地谱面文件（osu!.db / Songs），已跳过。": " score(s) whose beatmap files could not be found (osu!.db / Songs) were skipped.",
    " · 各项 pp 按占比分摊到总 pp（含 accuracy 与 bonus）": " · axis pp apportioned to the total pp (accuracy and bonus included)",
    "中位数 {value}{unit}": "median {value}{unit}",
    "峰值 {value}{unit} · {share}%": "peak {value}{unit} · {share}%",
    "按 Top 200 每图最佳成绩的官方 pp 分量（Aim / Speed / Reading），以 0.95^i 加权后归一化；中心点偏移表示倾向，不是百分位。各项 pp 按占比分摊到表现分（含 accuracy 与 bonus）。": "Official pp components (Aim / Speed / Reading) of the best score per map (Top 200), weighted by 0.95^i and normalised; the centre offset shows tendency, not a percentile. Axis pp are apportioned to the total pp (accuracy and bonus included).",
    "每月取截至当月全部成绩，按谱面去重后取 Top200，用 0.95^i 加权求和，并加上 bonus pp（416.6667 × (1 − 0.995^N)，N = 当月去重谱面数，最多 1000）。": "Each month: all scores up to month end, best per map, Top 200, 0.95^i weighted sum, plus bonus pp (416.6667 × (1 − 0.995^N), N = de-duplicated maps that month, capped at 1000).",
    "每条成绩按其 mods 下的 SR 计入；纵轴为占比；橙色虚线（旁标数值）为中位数，粉色圆点为峰值（标注横纵坐标）。": "Each score counted at its SR with mods; y = share; orange dashed line (with value) = median, pink dot = peak (labelled).",
    "每条成绩的总 pp；纵轴为占比；橙色虚线（旁标数值）为中位数，粉色圆点为峰值（标注横纵坐标）。": "Each score's total pp; y = share; orange dashed line (with value) = median, pink dot = peak (labelled).",
    " · AIM / SPEED / READING 为纯三轴分量；ACC PP 与 BONUS 单列，不计入三元图": " · AIM / SPEED / READING are the pure three component pp values; ACC PP and BONUS are listed separately and not part of the radar",
    "IF FC 总 pp": "IF FC total pp",
    "悬停总 pp 查看各项明细。四项分量不能直接相加。IF FC 按当前准确率、零失误和满连击重新计算。": "Hover over Total pp for details. The four components do not add up directly. IF FC assumes the same accuracy, no misses and full combo.",
    "四项分量不能直接相加。IF FC 按当前准确率、零失误和满连击重新计算。": "The four components do not add up directly. IF FC assumes the same accuracy, no misses and full combo.",
    "点按或悬停总 pp 查看各项明细。四项分量不能直接相加。IF FC 按当前准确率、零失误和满连击重新计算。": "Tap or hover over Total pp for details. The four components do not add up directly. IF FC assumes the same accuracy, no misses and full combo.",
    "按 Top 200 每图最佳成绩的官方 pp 分量（Aim / Speed / Reading），以 0.95^i 加权后归一化；中心点偏移表示倾向，不是百分位。三元图仅含 AIM / SPEED / READING 三项；ACC PP 与 BONUS 单列显示。": "Official pp components (Aim / Speed / Reading) of the best score per map (Top 200), weighted by 0.95^i and normalised; the centre offset shows tendency, not a percentile. The radar only contains AIM / SPEED / READING; ACC PP and BONUS are listed separately.",
    " · 官方总 pp = Norm(1.1, Aim/Speed/Accuracy/Reading) × 1.12 + bonus，单项相加不等于总 pp": " · official total pp = Norm(1.1, Aim/Speed/Accuracy/Reading) × 1.12 + bonus; the individual items do not add up to the total pp",
    "总 pp = Norm(1.1, Aim/Speed/Accuracy/Reading) × 1.12（官方公式，所以四项相加不等于总 pp）；IF FC = 保持当前 accuracy、miss=0、满连击重算。": "Total pp = Norm(1.1, Aim/Speed/Accuracy/Reading) × 1.12 (official formula, so the four components do not add up to the total); IF FC = recomputed with the same accuracy, miss=0 and full combo.",
}

# Regex patterns for backend messages containing numbers / variable parts.
EN_PATTERNS: list[tuple[str, str]] = [
    (
        r"^重算失败，正在重试（(?P<a>\d+)/(?P<b>\d+)）$",
        "Recompute failed, retrying ({a}/{b})",
    ),
    (r"^(\d+) 张谱面无法获取，对应成绩没有 pp 分量。$", "{n} beatmap(s) could not be fetched; those scores have no pp components."),
    (r"^(\d+) 条成绩无法计算官方 pp 分量。$", "{n} score(s) could not be computed by the official engine."),
    (r"^官方 pp 分量计算失败：(?P<detail>.*)$", "Official pp component computation failed: {detail}"),
    (r"^解析 (\d+) 张谱面（缺失并发下载）$", "Resolving {n} beatmaps (downloading missing ones)"),
    (r"^计算官方 pp 分量 (\d+) 条$", "Computing official pp components for {n} scores"),
    (r"^补取难度属性 (\d+) 条$", "Fetching missing attributes for {n} scores"),
    (r"^补取难度属性 (\d+)/(\d+)$", "Fetching missing attributes {a}/{b}"),
    (r"^补全谱面标签 (\d+)/(\d+)$", "Loading tags {a}/{b}"),
    (r"^补全谱面标签（(\d+) 个谱面集）…$", "Loading tags for {n} beatmap sets…"),
    (r"^准备谱面 (\d+)/(\d+)$", "Preparing beatmaps {a}/{b}"),
    (r"^计算官方 pp 分量 (\d+)/(\d+)$", "Computing official pp components {a}/{b}"),
    (r"^合并 stable 成绩 (\d+)/(\d+)$", "Merging stable scores {a}/{b}"),
    (r"^读取 (\d+) 张谱面$", "Fetching {n} beatmaps"),
    (r"^难度属性 (\d+)/(\d+)$", "Difficulty attributes {a}/{b}"),
    (r"^(\d+) 条成绩缺少难度属性，技能图的可信度下降。$", "{n} score(s) are missing difficulty attributes; the skill chart is less reliable."),
    (
        r"^表现分估算（加权和 \+ bonus）与官方 pp 相差 (?P<delta>[+-]?[\d.]+)%，可能是 best 列表不完整，或成绩口径（lazer/legacy）不同。$",
        "Estimated PP total (weighted sum + bonus) differs from official pp by {delta}% — the best list may be incomplete or score origin (lazer/legacy) differs.",
    ),
    (r"^有效成绩只有 (\d+) 条，画像仅作方向参考。$", "Only {n} valid scores — the profile is only a rough direction."),
    (r"^当前是演示数据：.*$", "Demo data: not a real player."),
    (r"^没有 player (?P<p>\S+) 的 (?P<m>official|all) 分析；先运行 scripts/import_all_players\.py$", "No {m} analysis for player {p}; run scripts/import_all_players.py first."),
    (r"^验证失败（HTTP (?P<code>\d+)）：(?P<detail>.*)$", "Verification failed (HTTP {code}): {detail}"),
    (r"^无法连接 osu! API：(?P<detail>.*)$", "Cannot reach the osu! API: {detail}"),
    (r"^对账偏差 Δ(?P<delta>[+-]?[\d.]+)%$", "Reconcile Δ{delta}%"),
    (r"^局部成绩重新计算：.*$", "Local recompute"),
    ('^官方引擎：(?P<engine>.+)。$', 'Official engine: {engine}.'),
    ('^本地成绩：lazer (?P<lazer>\\d+) 条 \\+ stable (?P<stable>\\d+) 条（合并后参与计算 (?P<used>\\d+) 条）。$', 'Local scores: lazer {lazer} + stable {stable} ({used} used after merge).'),
    ('^按官网口径排除了 (?P<n>\\d+) 条不可计 pp 的成绩。$', '{n} score(s) not eligible for pp were excluded per the official rules.'),
    ('^stable 有 (?P<n>\\d+) 条成绩找不到本地谱面文件（osu!\\.db / Songs），已跳过。$', '{n} stable score(s) have no local beatmap file (osu!.db / Songs) and were skipped.'),
    ('^stable 读取失败：(?P<detail>.*)$', 'Failed to read stable: {detail}'),
    ('^当前为“包含全部成绩”模式：(?P<n>\\d+) 条官网不计 pp 的成绩也纳入了表现分统计，结果仅作本地参考。$', '"All scores" mode: {n} scores that are not pp-eligible are included in the PP total; local reference only.'),
]
_COMPILED_EN = [(re.compile(pattern), template) for pattern, template in EN_PATTERNS]


def language_catalog(extra: dict[str, str]) -> dict:
    """Expose the same backend messages and conversion rules to the browser."""
    return {
        "en": {**EN, **extra},
        "patterns": [(pattern.replace("(?P<", "(?<"), text) for pattern, text in EN_PATTERNS],
        "tw": _TW_CHAR_MAP,
        "phrases": _TW_PHRASES,
    }


def current_language() -> str:
    return _current


def resolve_language(code: str) -> str:
    if code == "system":
        from PySide6.QtCore import QLocale

        system = QLocale.system()
        code = next(iter(system.uiLanguages()), system.name())
    parts = code.replace("_", "-").casefold().split("-")
    if parts[0] == "zh":
        if "hans" in parts:
            return "zh_CN"
        return "zh_TW" if ({"tw", "hk", "mo", "hant"} & set(parts)) else "zh_CN"
    return "en"


def language_name(code: str | None = None) -> str:
    wanted = code or _current
    for item_code, item_name in LANGUAGES:
        if item_code == wanted:
            return t(item_name) if wanted == "system" else item_name
    return _current


def set_language(code: str) -> str:
    global _current
    if code in _LANGUAGE_CODES or code.lower().startswith(("zh-", "en-", "zh_", "en_")):
        _current = resolve_language(code)
    return _current


def _tw_fallback(text: str) -> str:
    out = text
    for simplified, traditional in _TW_PHRASES.items():
        out = out.replace(simplified, traditional)
    if not _TW_CHAR_MAP:
        return out
    return "".join(_TW_CHAR_MAP.get(ch, ch) for ch in out)


def _format(template: str, kwargs: dict[str, Any]) -> str:
    if not kwargs:
        return template
    try:
        return template.format(**kwargs)
    except (KeyError, IndexError, ValueError):
        return template


def t(source: str, **kwargs: Any) -> str:
    """Translate a UI source string (keys are Simplified Chinese)."""
    if not isinstance(source, str):
        return source
    template = source
    if _current == "en":
        template = EN.get(source, source)
    elif _current == "zh_TW":
        template = _tw_fallback(source)
    return _format(template, kwargs)


def t_dynamic(value: Any, **kwargs: Any) -> str:
    """Translate backend-generated text (messages, warnings, errors)."""
    if value is None:
        return ""
    source = str(value)
    if prefix := re.match(r"^(\d+/\d+ · )(.+)$", source):
        return prefix[1] + t_dynamic(prefix[2], **kwargs)
    out = source
    if _current == "en":
        if source in EN:
            out = EN[source]
        else:
            for pattern, template in _COMPILED_EN:
                match = pattern.match(source)
                if match:
                    groups = match.groups()
                    values = dict(zip(("a", "b"), groups))
                    if groups:
                        values["n"] = groups[0]
                    out = _format(template, {**values, **match.groupdict()})
                    break
    elif _current == "zh_TW":
        out = _tw_fallback(source)
    return _format(out, kwargs)
