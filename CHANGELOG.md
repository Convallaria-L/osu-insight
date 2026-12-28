# Changelog

## v0.2.1 (2026-12-29)

修复 v0.2.0 在另一台电脑上的 API/本地分析问题，版本号保持 0.2.x。

### 修复与改进

- API 首次分析缺少三维 pp 分量、SR 显示为无 mod 值：
  - `.osu` 下载增加 429/5xx/网络瞬时错误重试；
  - 优先使用本地 stable/lazer 谱面索引；
  - bridge 未覆盖的成绩自动补取 osu! API 的 mods 难度属性，修正开 mod 后的 SR；
  - 兜底失败时在警告/日志里列出缺失谱面 ID 与 bridge 错误。
- 本地分析 `exit 1` 诊断增强：
  - 错误页显示实际子进程输出并附带日志路径；
  - 完整输出写入 `logs/local_import.log`，CLI 未捕获异常写入 `logs/cli_error.log`；
  - `client.realm` 复制失败时重试并提示退出 osu!lazer；
  - Realm 返回 0 条成绩时明确提示 lazer schema 与 bridge 版本不匹配；
  - 修正非默认路径下 lazer 文件库的地图导出位置。
- 测试增加到 104 个。

## v0.2.0 (2026-12-28)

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
