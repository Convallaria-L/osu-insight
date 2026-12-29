-- osu-insight — SQLite schema (v1)
-- 目标：单机/小规模部署，WAL 模式，所有时间戳为 UTC ISO-8601 字符串。
-- 说明：
--   * scores.pp / beatmap_difficulty.* 一律以 osu! 服务端返回值为准（source='api'）。
--   * mods_sig 是规范化后的 mods 签名，例如 "NM" / "HD+HR" / "DT@1.35"。
--   * engine_version 记录算法代次（如 "api-2026-07" / "rosu-pp-py@4.0.2"），
--     用于在官方 pp 更新后批量失效派生数据。

PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;
PRAGMA busy_timeout = 5000;

CREATE TABLE IF NOT EXISTS schema_meta (
    key         TEXT PRIMARY KEY,
    value       TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);

-- ---------------------------------------------------------------------------
-- 玩家
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS users (
    id              INTEGER PRIMARY KEY,          -- osu! user id
    username        TEXT    NOT NULL,
    country_code    TEXT,
    avatar_url      TEXT,
    cover_url       TEXT,
    pp              REAL,
    global_rank     INTEGER,
    country_rank    INTEGER,
    accuracy        REAL,
    play_count      INTEGER,
    play_time       INTEGER,                      -- 秒
    level           REAL,
    is_restricted   INTEGER NOT NULL DEFAULT 0,
    is_active       INTEGER NOT NULL DEFAULT 1,
    raw_json        TEXT,                          -- 原始响应，便于回溯字段
    fetched_at      TEXT    NOT NULL,
    updated_at      TEXT    NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_users_pp ON users(pp DESC);

-- 每次抓取 profile 都留一条快照，用于自建 pp/排名历史
CREATE TABLE IF NOT EXISTS user_snapshots (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id         INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    captured_at     TEXT    NOT NULL,
    pp              REAL,
    global_rank     INTEGER,
    country_rank    INTEGER,
    accuracy        REAL,
    play_count      INTEGER,
    play_time       INTEGER,
    UNIQUE (user_id, captured_at)
);

CREATE INDEX IF NOT EXISTS idx_snapshots_user_time
    ON user_snapshots(user_id, captured_at);

-- ---------------------------------------------------------------------------
-- 谱面
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS beatmaps (
    id              INTEGER PRIMARY KEY,          -- beatmap id
    beatmapset_id   INTEGER,
    mode            TEXT    NOT NULL DEFAULT 'osu',
    status          TEXT,                          -- ranked/approved/loved/qualified/...
    artist          TEXT,
    title           TEXT,
    creator         TEXT,
    version         TEXT,                          -- 难度名
    star_rating     REAL,                          -- NM 星数（服务端）
    bpm             REAL,
    ar              REAL,                          -- 基础值（NM）
    od              REAL,
    cs              REAL,
    hp              REAL,
    drain_time      INTEGER,                       -- 秒（hit_length）
    total_length    INTEGER,                       -- 秒
    max_combo       INTEGER,
    count_circles   INTEGER,
    count_sliders   INTEGER,
    count_spinners  INTEGER,
    ranked_date     TEXT,
    tags            TEXT,
    raw_json        TEXT,
    fetched_at      TEXT    NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_beatmaps_sr ON beatmaps(star_rating);
CREATE INDEX IF NOT EXISTS idx_beatmaps_mode_sr ON beatmaps(mode, star_rating);
CREATE INDEX IF NOT EXISTS idx_beatmaps_set ON beatmaps(beatmapset_id);

-- 按 (谱面, mods) 缓存服务端难度属性；跨玩家共享，是降低 API 配额的关键表
CREATE TABLE IF NOT EXISTS beatmap_difficulty (
    beatmap_id                       INTEGER NOT NULL REFERENCES beatmaps(id) ON DELETE CASCADE,
    ruleset                          TEXT    NOT NULL DEFAULT 'osu',
    mods_sig                         TEXT    NOT NULL,
    star_rating                      REAL,
    aim                              REAL,
    speed                            REAL,
    reading                          REAL,
    flashlight                       REAL,
    speed_note_count                 REAL,
    slider_factor                    REAL,
    aim_top_weighted_slider_factor   REAL,
    speed_top_weighted_slider_factor REAL,
    max_combo                        INTEGER,
    ar                               REAL,          -- mod 调整后的 AR（若接口返回）
    od                               REAL,          -- mod 调整后的 OD（若接口返回）
    source                           TEXT    NOT NULL DEFAULT 'api',  -- api | rosu-pp | osu-tools
    engine_version                   TEXT    NOT NULL,
    computed_at                      TEXT    NOT NULL,
    PRIMARY KEY (beatmap_id, ruleset, mods_sig)
);

-- ---------------------------------------------------------------------------
-- 成绩
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS scores (
    id                  INTEGER PRIMARY KEY,       -- osu! score id
    user_id             INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    beatmap_id          INTEGER NOT NULL REFERENCES beatmaps(id),
    ruleset             TEXT    NOT NULL DEFAULT 'osu',
    mods_sig            TEXT    NOT NULL,
    mods_json           TEXT    NOT NULL,          -- 原始 mods（含 settings，用于展示）
    pp                  REAL,                      -- 服务端 pp；loved/unranked 可能为 NULL
    accuracy            REAL,
    max_combo           INTEGER,
    n300                INTEGER,
    n100                INTEGER,
    n50                 INTEGER,
    nmiss               INTEGER,
    nkatu               INTEGER,
    ngeki               INTEGER,
    rank                TEXT,                      -- X/SH/S/A/...
    total_score         INTEGER,
    is_perfect_combo    INTEGER,
    is_lazer            INTEGER,
    ended_at            TEXT,
    weight              REAL,                      -- best 接口返回的权重（0.95^i）
    raw_json            TEXT,
    fetched_at          TEXT    NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_scores_user_pp ON scores(user_id, pp DESC);
CREATE INDEX IF NOT EXISTS idx_scores_user_time ON scores(user_id, ended_at DESC);
CREATE INDEX IF NOT EXISTS idx_scores_beatmap ON scores(beatmap_id);
CREATE INDEX IF NOT EXISTS idx_scores_user_mods ON scores(user_id, mods_sig);

-- ---------------------------------------------------------------------------
-- 分析结果与任务
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS analyses (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id         INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    kind            TEXT    NOT NULL,              -- profile | comparison | recommendation
    engine_version  TEXT    NOT NULL,
    payload_json    TEXT    NOT NULL,
    created_at      TEXT    NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_analyses_lookup
    ON analyses(user_id, kind, created_at DESC);

-- Minimal snapshots collected by an explicit skill comparison. A partial
-- lookup must never replace a player's full profile or update their history.
CREATE TABLE IF NOT EXISTS skill_references (
    user_id         INTEGER PRIMARY KEY,
    payload_json    TEXT NOT NULL,
    fetched_at      TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS jobs (
    id              TEXT PRIMARY KEY,              -- uuid
    kind            TEXT    NOT NULL,              -- analyze_player | prefetch_maps | ...
    user_id         INTEGER REFERENCES users(id) ON DELETE SET NULL,
    status          TEXT    NOT NULL,              -- queued | running | done | failed | cancelled
    progress        REAL    NOT NULL DEFAULT 0,    -- 0..1
    message         TEXT,
    error           TEXT,
    created_at      TEXT    NOT NULL,
    started_at      TEXT,
    finished_at     TEXT
);

CREATE INDEX IF NOT EXISTS idx_jobs_status ON jobs(status, created_at);

-- ---------------------------------------------------------------------------
-- HTTP 缓存（可选；也可用磁盘 JSON 缓存）
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS http_cache (
    key         TEXT PRIMARY KEY,                  -- sha256(method + url + body)
    url         TEXT    NOT NULL,
    status      INTEGER,
    body        TEXT,
    fetched_at  TEXT    NOT NULL,
    expires_at  TEXT
);

CREATE INDEX IF NOT EXISTS idx_http_cache_expiry ON http_cache(expires_at);
