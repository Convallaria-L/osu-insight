# osu-insight v0.2.0

首个公开版本（Windows 桌面版 + 可选浏览器前端）。

## 功能

- API 玩家分析：官方 best 200、官方 pp 对照、Top 200 成绩表
- 本地成绩分析：osu!lazer（client.realm）与 stable（scores.db）合并
- 官方 ppy.osu.Game C# 引擎（self-contained bridge），计算 Aim/Speed/Reading/ACC pp 与 IF FC
- Aim/Speed/Reading 三维技能模型；Mods/tags/星数/PP 分布；排名走势（按日期）
- 浅色/深色主题；简体中文 / 繁體中文 / English
- 官方星数气泡、玩家头像下载、本地成绩缓存、自动补全 tags
- Windows onedir EXE，不依赖 Python / .NET / 浏览器

## 发布包

- 不包含 `.osu` 谱面、API 凭据、本地数据库或玩家分析
- 不包含开发者本机缓存；本地 lazer 首次分析会自动导出用户自己的谱面
- 首次 API/本地分析需要联网下载缺失谱面与补全 tags
- 官方 bridge 内含 `ppy.osu.Game.Resources`（CC BY-NC 4.0）；osu! wiki 的 Mod 图标同为 CC BY-NC 4.0
- 项目代码 MIT，第三方许可见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)

## 已知限制

- API 单人 best 上限 200 条，没有全量历史 / 排行榜 API
- API 配额 60 请求/分钟；首次补全 tags 需要时间
- Windows EXE 尚未代码签名；正式二进制发布前请自行决定是否签名
- 本地 lazer 构建的 bridge 需要与 Realm schema 匹配；升级 lazer 后可能需要更新 NuGet 包
- 界面版本徽章仍为 beta

## 维护者

联系：18657108780@163.com
