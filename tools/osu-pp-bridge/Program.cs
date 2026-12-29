using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text;
using System.Text.Json;
using System.Text.Json.Serialization;
using osu.Framework.Logging;
using osu.Framework.Platform;
using Newtonsoft.Json;
using JsonSerializer = System.Text.Json.JsonSerializer;
using osu.Game.Beatmaps;
using osu.Game.Beatmaps.Legacy;
using osu.Game.Database;
using osu.Game.Extensions;
using osu.Game.Online.API;
using osu.Game.Rulesets.Mods;
using osu.Game.Rulesets.Osu;
using osu.Game.Rulesets.Osu.Difficulty;
using osu.Game.Rulesets.Osu.Mods;
using osu.Game.Rulesets.Scoring;
using osu.Game.Scoring;
using osu.Game.Scoring.Legacy;
using Realms;

namespace OsuPpBridge;

public sealed class ScoreInput
{
    [JsonPropertyName("beatmap_path")]
    public string BeatmapPath { get; set; } = "";

    [JsonPropertyName("beatmap_id")]
    public int? BeatmapId { get; set; }

    [JsonPropertyName("mods")]
    public int Mods { get; set; }

    [JsonPropertyName("mods_json")]
    public string? ModsJson { get; set; }

    [JsonPropertyName("statistics")]
    public Dictionary<string, int>? Statistics { get; set; }

    [JsonPropertyName("n300")]
    public int N300 { get; set; }

    [JsonPropertyName("n100")]
    public int N100 { get; set; }

    [JsonPropertyName("n50")]
    public int N50 { get; set; }

    [JsonPropertyName("nmiss")]
    public int NMiss { get; set; }

    [JsonPropertyName("max_combo")]
    public int MaxCombo { get; set; }

    [JsonPropertyName("total_score")]
    public long TotalScore { get; set; }

    [JsonPropertyName("accuracy")]
    public double? Accuracy { get; set; }

    [JsonPropertyName("is_legacy")]
    public bool IsLegacy { get; set; } = true;

    [JsonPropertyName("clock_rate")]
    public double? ClockRate { get; set; }
}

public sealed class BatchInput
{
    [JsonPropertyName("scores")]
    public List<ScoreInput> Scores { get; set; } = new();
}

public static class Program
{
    private static readonly JsonSerializerOptions JsonOptions = new()
    {
        WriteIndented = true,
        Encoder = System.Text.Encodings.Web.JavaScriptEncoder.UnsafeRelaxedJsonEscaping,
    };

    private readonly record struct DifficultyKey(string Path, string? ModsJson, int Mods, bool Legacy, double? Rate);

    private static DifficultyKey keyFor(ScoreInput score) =>
        new(score.BeatmapPath, score.ModsJson, score.Mods, score.IsLegacy, score.ClockRate);

    private static readonly Dictionary<DifficultyKey, (LocalWorkingBeatmap Working, OsuDifficultyAttributes Difficulty)> DifficultyCache = new();

    public static int Main(string[] args)
    {
        Logger.Enabled = false;
        try
        {
            // The desktop app reads redirected JSON as UTF-8, even when the
            // current Windows console uses a legacy code page.
            var utf8 = new UTF8Encoding(encoderShouldEmitUTF8Identifier: false);
            if (Console.IsOutputRedirected)
                Console.SetOut(new StreamWriter(Console.OpenStandardOutput(), utf8) { AutoFlush = true });
            if (Console.IsErrorRedirected)
                Console.SetError(new StreamWriter(Console.OpenStandardError(), utf8) { AutoFlush = true });
            if (args.Length == 0 && Console.IsInputRedirected)
                Console.SetIn(new StreamReader(Console.OpenStandardInput(), utf8));

            if (args.Length >= 4 && args[0] == "--export-maps")
                return exportMaps(args[1], args[2], args[3], args.ElementAtOrDefault(4));

            if (args.Length >= 2 && args[0] == "--realm")
                return dumpRealm(args[1]);

            string json = args.Length > 0
                ? System.IO.File.ReadAllText(args[0])
                : Console.In.ReadToEnd();

            var input = JsonSerializer.Deserialize<BatchInput>(json, new JsonSerializerOptions
            {
                PropertyNameCaseInsensitive = true,
            }) ?? throw new InvalidOperationException("invalid input JSON");

            // Stream complete JSON lines to the local importer without restarting
            // the ruleset. Other clients still receive one ordinary JSON document.
            bool stream = args.Length == 2 && args[1] == "--stream";
            int done = 0;
            var remaining = input.Scores.CountBy(keyFor).ToDictionary();
            var results = new List<object>();
            var ruleset = new OsuRuleset();
            bool hasError = false;

            foreach (var scoreInput in input.Scores)
            {
                var key = keyFor(scoreInput);
                try
                {
                    results.Add(Compute(ruleset, scoreInput, key));
                }
                catch (Exception ex)
                {
                    hasError = true;
                    results.Add(new
                    {
                        beatmap_path = scoreInput.BeatmapPath,
                        mods = scoreInput.Mods,
                        error = $"{ex.GetType().Name}: {ex.Message}",
                    });
                }
                // Most local maps are played only once. Release decoded maps as
                // soon as their final score is ready, even on a per-score error.
                if (--remaining[key] == 0)
                    DifficultyCache.Remove(key);

                done++;
                if (stream && (done is 20 or 75 || results.Count >= 100 || done == input.Scores.Count))
                {
                    Console.WriteLine(JsonSerializer.Serialize(new { results }));
                    results.Clear();
                }
            }

            if (!stream || done == 0)
                Console.WriteLine(JsonSerializer.Serialize(new { results }, JsonOptions));
            return hasError ? 1 : 0;
        }
        catch (Exception ex)
        {
            Console.Error.WriteLine($"{ex.GetType().Name}: {ex.Message}");
            return 2;
        }
    }

    private static int exportMaps(string realmPath, string filesDir, string outDir, string? selectionPath)
    {
        // A desktop import only needs the files behind the player's scores. Resolve
        // the exact Realm keys from this scan. Never treat a bad list as "all maps".
        var selection = selectionPath == null ? null
            : JsonSerializer.Deserialize<Dictionary<int, Guid>>(File.ReadAllText(selectionPath))
              ?? throw new InvalidDataException("invalid map selection");

        Directory.CreateDirectory(outDir);

        string realmDir = Path.GetDirectoryName(Path.GetFullPath(realmPath))!;
        var realmStorage = new NativeStorage(realmDir);
        using var access = new RealmAccess(realmStorage, Path.GetFileName(realmPath));

        var fileStorage = new NativeStorage(filesDir);
        var fileStore = new RealmFileStore(access, fileStorage);

        int exported = 0;
        int missing = 0;

        void exportOne(BeatmapInfo beatmap)
        {
            var namedFile = beatmap.File;
            var bytes = namedFile == null ? null : fileStore.Store.Get(namedFile.File.GetStoragePath());
            if (bytes == null || bytes.Length == 0)
            {
                missing++;
                return;
            }

            string target = Path.Combine(outDir, $"{beatmap.OnlineID}.osu");
            string temp = target + $".{Guid.NewGuid():N}.part";
            try
            {
                File.WriteAllBytes(temp, bytes);
                File.Move(temp, target, overwrite: true);
                exported++;
            }
            finally
            {
                File.Delete(temp);
            }
        }

        access.Run(realm =>
        {
            if (selection == null)
            {
                foreach (var beatmap in realm.All<BeatmapInfo>())
                    if (beatmap.OnlineID > 0)
                        exportOne(beatmap);
                return;
            }

            foreach (var (onlineId, key) in selection)
            {
                var beatmap = realm.Find<BeatmapInfo>(key);
                if (onlineId <= 0 || beatmap == null || beatmap.OnlineID != onlineId)
                {
                    missing++;
                    continue;
                }
                exportOne(beatmap);
            }
        });

        Console.WriteLine(JsonSerializer.Serialize(new
        {
            exported,
            missing,
            out_dir = outDir,
        }, JsonOptions));
        return 0;
    }

    private static int dumpRealm(string realmPath)
    {
        string directory = Path.GetDirectoryName(Path.GetFullPath(realmPath))!;
        string filename = Path.GetFileName(realmPath);
        var storage = new NativeStorage(directory);
        using var access = new RealmAccess(storage, filename);

        var dump = access.Run(realm =>
        {
            var all = realm.All<ScoreInfo>().ToList();
            return new
            {
                total = all.Count,
                scores = all.Select(score => new
                {
                    id = score.ID,
                    online_id = score.OnlineID,
                    legacy_online_id = score.LegacyOnlineID,
                    beatmap_id = score.BeatmapInfo?.OnlineID,
                    beatmap_key = score.BeatmapInfo?.ID,
                    beatmap_hash = score.BeatmapHash,
                    beatmap = score.BeatmapInfo?.ToString(),
                    star_rating = score.BeatmapInfo?.StarRating,
                    beatmap_status = score.BeatmapInfo?.Status.ToString(),
                    ruleset = score.Ruleset?.ShortName,
                    user_id = score.RealmUser?.OnlineID,
                    username = score.RealmUser?.Username,
                    country_code = score.RealmUser?.CountryCode,
                    ranked = score.Ranked,
                    mods_json = score.ModsJson,
                    is_legacy = score.IsLegacyScore,
                    total_score = score.TotalScore,
                    legacy_total_score = score.LegacyTotalScore,
                    max_combo = score.MaxCombo,
                    accuracy = Math.Round(score.Accuracy * 100, 2),
                    pp = score.PP,
                    rank = score.Rank.ToString(),
                    statistics_json = score.StatisticsJson,
                    date = score.Date,
                }).ToList(),
            };
        });

        Console.WriteLine(JsonSerializer.Serialize(dump, JsonOptions));
        return 0;
    }

    private static object Compute(OsuRuleset ruleset, ScoreInput input, DifficultyKey cacheKey)
    {
        List<Mod> mods;

        if (!string.IsNullOrWhiteSpace(input.ModsJson))
        {
            var apiMods = JsonConvert.DeserializeObject<APIMod[]>(input.ModsJson) ?? Array.Empty<APIMod>();
            mods = apiMods.Select(m => m.ToMod(ruleset)).Where(m => m != null).Cast<Mod>().ToList();
        }
        else
        {
            mods = new List<Mod>(ruleset.ConvertFromLegacyMods((LegacyMods)input.Mods));
        }

        if (input.IsLegacy && !mods.OfType<ModClassic>().Any())
            mods.Add(ruleset.CreateMod<ModClassic>()!);

        applyClockRate(mods, input.ClockRate);

        if (!DifficultyCache.TryGetValue(cacheKey, out var cached))
        {
            var map = new LocalWorkingBeatmap(input.BeatmapPath);
            var difficultyAttributes = (OsuDifficultyAttributes)ruleset
                .CreateDifficultyCalculator(map)
                .Calculate(mods.ToArray());
            cached = (map, difficultyAttributes);
            DifficultyCache[cacheKey] = cached;
        }

        var working = cached.Working;
        var difficulty = cached.Difficulty;

        var score = new ScoreInfo(working.BeatmapInfo, ruleset.RulesetInfo)
        {
            IsLegacyScore = input.IsLegacy,
            LegacyTotalScore = input.IsLegacy ? input.TotalScore : null,
            TotalScore = input.TotalScore,
            MaxCombo = input.MaxCombo,
            Mods = mods.ToArray(),
        };

        if (input.Statistics is { Count: > 0 })
        {
            foreach ((string key, int value) in input.Statistics)
            {
                if (toHitResult(key) is { } result)
                    score.Statistics[result] = value;
            }
        }
        else
        {
            score.Statistics[HitResult.Great] = input.N300;
            score.Statistics[HitResult.Ok] = input.N100;
            score.Statistics[HitResult.Meh] = input.N50;
            score.Statistics[HitResult.Miss] = input.NMiss;
        }

        if (input.IsLegacy)
        {
            LegacyScoreDecoder.PopulateMaximumStatistics(score, working);
            StandardisedScoreMigrationTools.UpdateToLatestScoring(score, working);
        }
        else if (input.Accuracy is { } accuracy)
        {
            // Lazer scores already carry the authoritative accuracy; do not let the
            // legacy/standardised migration recompute it from a partial stat set.
            score.Accuracy = accuracy;
        }
        else
        {
            StandardisedScoreMigrationTools.UpdateToLatestScoring(score, working);
        }

        var performance = ruleset.CreatePerformanceCalculator()
            ?? throw new InvalidOperationException("no performance calculator for osu! ruleset");

        var attributes = performance.Calculate(score, difficulty);
        var osuAttributes = (OsuPerformanceAttributes)attributes;

        // "If FC" total pp: same mods / accuracy / judgment counts, but with
        // no misses and the beatmap's maximum combo.  The performance
        // calculator reads score.Accuracy (not the raw statistics) for the
        // accuracy component, so the current accuracy is preserved even though
        // the miss statistic is zeroed for the simulated full combo.
        double fcTotal = attributes.Total;
        if (score.Statistics.GetValueOrDefault(HitResult.Miss) > 0
            || score.MaxCombo < difficulty.MaxCombo)
        {
            var fcScore = new ScoreInfo(working.BeatmapInfo, ruleset.RulesetInfo)
            {
                IsLegacyScore = score.IsLegacyScore,
                LegacyTotalScore = score.LegacyTotalScore,
                TotalScore = score.TotalScore,
                MaxCombo = difficulty.MaxCombo,
                Mods = score.Mods,
            };
            foreach (var pair in score.Statistics)
                fcScore.Statistics[pair.Key] = pair.Value;
            fcScore.Statistics[HitResult.Miss] = 0;
            fcScore.Accuracy = score.Accuracy;
            var fcAttributes = performance.Calculate(fcScore, difficulty);
            fcTotal = fcAttributes.Total;
        }

        return new
        {
            beatmap_path = input.BeatmapPath,
            beatmap_id = input.BeatmapId,
            mods = input.Mods,
            is_legacy = input.IsLegacy,
            pp = round(attributes.Total),
            pp_fc = round(fcTotal),
            pp_aim = round(osuAttributes.Aim),
            pp_speed = round(osuAttributes.Speed),
            pp_accuracy = round(osuAttributes.Accuracy),
            pp_reading = round(osuAttributes.Reading),
            pp_flashlight = round(osuAttributes.Flashlight),
            stars = round(difficulty.StarRating),
            aim = round(difficulty.AimDifficulty),
            speed = round(difficulty.SpeedDifficulty),
            reading = round(difficulty.ReadingDifficulty),
            flashlight = round(difficulty.FlashlightDifficulty),
            slider_factor = round(difficulty.SliderFactor),
            max_combo = difficulty.MaxCombo,
            accuracy = round(score.Accuracy * 100),
            legacy_total_score = score.LegacyTotalScore,
            total_score = score.TotalScore,
            statistics = new
            {
                great = score.Statistics.GetValueOrDefault(HitResult.Great),
                ok = score.Statistics.GetValueOrDefault(HitResult.Ok),
                meh = score.Statistics.GetValueOrDefault(HitResult.Meh),
                miss = score.Statistics.GetValueOrDefault(HitResult.Miss),
            },
            error = (string?)null,
        };
    }

    private static HitResult? toHitResult(string key)
    {
        if (string.IsNullOrWhiteSpace(key) || key.Equals("none", StringComparison.OrdinalIgnoreCase))
            return null;

        string pascal = string.Concat(
            key.Split('_', StringSplitOptions.RemoveEmptyEntries)
               .Select(part => char.ToUpperInvariant(part[0]) + part[1..]));

        return Enum.TryParse<HitResult>(pascal, true, out var result) ? result : null;
    }

    private static void applyClockRate(List<Mod> mods, double? clockRate)
    {
        if (clockRate is null || Math.Abs(clockRate.Value - 1.0) < 1e-6)
            return;

        foreach (var mod in mods)
        {
            switch (mod)
            {
                case OsuModDoubleTime dt:
                    dt.SpeedChange.Value = clockRate.Value;
                    break;
                case OsuModNightcore nc:
                    nc.SpeedChange.Value = clockRate.Value;
                    break;
                case OsuModHalfTime ht:
                    ht.SpeedChange.Value = clockRate.Value;
                    break;
                case OsuModDaycore dc:
                    dc.SpeedChange.Value = clockRate.Value;
                    break;
            }
        }
    }

    private static double? round(double? value, int digits = 2)
        => value is null ? null : Math.Round(value.Value, digits);
}
