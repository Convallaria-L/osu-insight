using System;
using System.IO;
using osu.Framework.Audio.Track;
using osu.Framework.Graphics.Textures;
using osu.Game.Beatmaps;
using osu.Game.Beatmaps.Formats;
using osu.Game.IO;
using osu.Game.Rulesets.Osu;
using osu.Game.Skinning;

namespace OsuPpBridge;

/// <summary>
/// Minimal <see cref="WorkingBeatmap"/> that reads a local .osu file.
/// Adapted from ppy/osu-tools' ProcessorWorkingBeatmap (MIT).
/// </summary>
public sealed class LocalWorkingBeatmap : WorkingBeatmap
{
    private readonly Beatmap beatmap;

    public LocalWorkingBeatmap(string file)
        : this(readFromFile(file))
    {
    }

    private LocalWorkingBeatmap(Beatmap beatmap)
        : base(beatmap.BeatmapInfo, null)
    {
        this.beatmap = beatmap;
        beatmap.BeatmapInfo.Ruleset = new OsuRuleset().RulesetInfo;
    }

    private static Beatmap readFromFile(string filename)
    {
        using var stream = File.OpenRead(filename);
        using var reader = new LineBufferedReader(stream);
        return Decoder.GetDecoder<Beatmap>(reader).Decode(reader);
    }

    protected override IBeatmap GetBeatmap() => beatmap;

    public override Texture GetBackground() => throw new NotImplementedException();

    protected override Track GetBeatmapTrack() => throw new NotImplementedException();

    protected override ISkin GetSkin() => throw new NotImplementedException();

    public override Stream GetStream(string storagePath) => throw new NotImplementedException();
}
