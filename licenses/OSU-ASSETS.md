# osu! assets and metadata

osu-insight is an **unofficial, non-commercial fan project**. It is not
affiliated with, endorsed by, or sponsored by ppy Pty Ltd or the osu! team.
"osu!" and related names, icons, sounds and artwork belong to ppy Pty Ltd or
their respective owners.

## Mod icons

The 69 PNG mod icons under `web/icons/mods/` are supplied by the osu! wiki
contributors. The additional lazer icons are unchanged. The UI scales the
images to fit tables and charts.

- [Game modifiers](https://osu.ppy.sh/wiki/en/Gameplay/Game_modifier)
- [Lazer mod images](https://github.com/ppy/osu-wiki/tree/master/wiki/Gameplay/Game_modifier_%28lazer%29/img/mods)
- [Official mod names](https://github.com/ppy/osu-web/blob/master/database/mods.json)

The osu! wiki content is published under **Creative Commons
Attribution-NonCommercial 4.0** (`LICENSE.md` in
<https://github.com/ppy/osu-wiki>, also included here as
`licenses/CC-BY-NC-4.0.txt`). The icons are used for identification of mods
inside the player's own scores. They are not relicensed by osu-insight's MIT
license. Keep the non-commercial restriction and attribution, and review
osu!'s current fan-content terms before a public release.

## related_tags metadata

`data/related_tags.json` (and the copy shipped as a seed cache) contains public
beatmap-page metadata such as `skillset/jumps` and `streams/flow aim`. It is
collected from osu! beatmap pages through the official API (`related_tags` on
`GET /beatmapsets/{id}`). The cache can be regenerated with
`scripts/fetch_related_tags.py` and is not a copy of beatmap files.

## Demo bundle

`demo/bundle.json` is a synthetic demo: public beatmap metadata plus synthetic
scores and attributes, used to exercise the UI without presenting a real
player's statistics.

## Beatmap files

No `.osu` beatmap files, audio, video or other copyrighted game content are
redistributed in the release package. At runtime, beatmaps are resolved from
the user's own osu! installation or downloaded from `osu.ppy.sh` on demand and
cached locally under `%LOCALAPPDATA%\osu-insight`.

## Player data and API credentials

All player data fetched with the user's own osu! API credentials is stored
locally under `%LOCALAPPDATA%\osu-insight`. The release archive contains no API
credentials, local score databases, or player-specific analyses.

## Important non-commercial dependency

The bundled official pp bridge includes `ppy.osu.Game.Resources`, which is
licensed under **Creative Commons Attribution-NonCommercial 4.0**
(`licenses/CC-BY-NC-4.0.txt`). The bridge may therefore carry non-commercial
restrictions in addition to its MIT code license. Do not use this release for
commercial purposes without reviewing that dependency.
