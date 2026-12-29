# osu-pp-bridge

A small C# console that computes **official** difficulty / pp using the same
`ppy.osu.Game` NuGet package as the live score processor.

- Target: `.NET 10`
- Engine: `ppy.osu.Game 2026.1204.0` (NuGet latest; compatible with lazer 2026.1223.1.0 Realm schema)
- Local `.osu` only; no API/OAuth needed
- MIT-licensed upstream code; this helper is local glue

## Build

```powershell
dotnet build tools/osu-pp-bridge
```

If `dotnet` is not on PATH, use the per-user SDK installed at
`%LOCALAPPDATA%\Microsoft\dotnet\dotnet.exe`.

## Compute pp from a JSON batch

```powershell
dotnet run --project tools/osu-pp-bridge -- data/lazer_input.json
```

Input:

```json
{
  "scores": [
    {
      "beatmap_path": "C:\\path\\to\\map.osu",
      "mods_json": "[{\"acronym\":\"HR\"}]",
      "statistics": {
        "great": 466, "ok": 21, "meh": 1,
        "ignore_hit": 294, "large_tick_hit": 125, "slider_tail_hit": 294
      },
      "max_combo": 907,
      "total_score": 1017885,
      "accuracy": 0.977091,
      "is_legacy": false
    }
  ]
}
```

For a long local import, append `--stream` after the input filename. Each
line is a JSON document with a `results` array in input order. The first two
updates arrive after 20 and 75 calculations. Subsequent batches contain up
to 100 results. A per-score error still occupies the original score's slot.

Output includes `pp`, `stars`, `aim`, `speed`, `reading`, `slider_factor`,
`pp_aim`, `pp_speed`, `pp_accuracy`, `pp_reading`.

### Legacy / stable scores

For stable scores use a mods **bitmask** instead of `mods_json`:

```json
{
  "beatmap_path": "...",
  "mods": 24,
  "n300": 583, "n100": 18, "n50": 0, "nmiss": 0,
  "max_combo": 909, "total_score": 1000000,
  "is_legacy": true
}
```

The bridge adds `ModClassic` automatically for legacy scores; this is required
for stable slider accuracy. For lazer scores, pass `mods_json` and the full
`statistics` dictionary from the game, plus the authoritative `accuracy`
(0..1). Do **not** pass `ModClassic` unless the score actually has `CL`.

## Dump local lazer scores

Copy the Realm first (the game may hold a lock):

```powershell
Copy-Item "$env:APPDATA\osu\client.realm" "$env:TEMP\client-copy.realm"
dotnet run --project tools/osu-pp-bridge -- --realm "$env:TEMP\client-copy.realm"
```

The dump includes beatmap id, star rating, mods JSON, statistics JSON,
accuracy, max combo, total score and the locally stored pp (often null).
The optional `beatmap_key` field is the local Realm primary key. It is valid
for the snapshot being read and is never used as an online ID.

## Export offline maps

Export every `.osu` from the lazer file store:

```powershell
python scripts/export_offline_maps.py
```

or call the bridge directly:

```powershell
dotnet tools/osu-pp-bridge/bin/Debug/net10.0/osu-pp-bridge.dll `
  --export-maps "$env:TEMP\client-copy.realm" "$env:APPDATA\osu" "data\offline_maps"
```

The arguments are `<realm-copy> <lazer-files-dir> <out-dir> [selection.json]`.
The bridge uses `RealmFileStore` and writes each file as `<beatmap_id>.osu`.
The desktop importer passes a temporary JSON object mapping missing online
beatmap IDs to the `beatmap_key` values from the same score dump. The bridge
looks up these keys directly and checks each online ID before copying.
An empty object exports nothing. Omit the file for an explicit full export.

Local result: **3,687 maps, 0 missing**. `import_lazer.py --offline` then
resolves everything from `data/offline_maps` without HTTP.

## Validation

`scripts/public_score_pp.py` fetches a public score page (no OAuth), downloads
the `.osu`, builds the input, and compares the bridge pp to the official pp.

```powershell
python scripts/public_score_pp.py 7872075703
python scripts/public_score_pp.py 7507601719
```

Verified on 2026-11-14:

| score | mods | official pp | bridge pp | delta |
|---|---|---|---|---|
| 7872075703 | HR | 99.79 | 99.79 | 0.00 |
| 7507601719 | HDHR | 116.065 | 116.06 | -0.00 |

Scores with `DA` / custom `DT` rate / `AL` / `RX` often have `pp = null` on the
website (not pp-eligible); the bridge still computes a value, but it cannot be
used as an official-pp validation for those.
