// Cuts, joins and renders videos with Windows' own editor (Windows.Media.Editing):
// nothing is downloaded. One plan as a line of JSON on stdin, one line of JSON back.
//   {"op":"look","path":…}   -> {"seconds":…,"w":…,"h":…,"sound":…}
//   {"op":"sound","path":…,"out":"x.wav|x.m4a|x.mp3"}
//   {"op":"frame","path":…,"at":…,"out":"x.jpg"}
//   {"op":"render","clips":[{"path","from","to","picture"}],"w","h","fill","volume","music","under","title","shown","out"}
using System;
using System.Collections;
using System.Collections.Generic;
using System.IO;
using System.Text;
using System.Threading;
using System.Web.Script.Serialization;
using Windows.Foundation;
using Windows.Media.Editing;
using Windows.Media.MediaProperties;
using Windows.Media.Transcoding;
using Windows.Storage;
using Map = System.Collections.Generic.Dictionary<string, object>;

static class Video
{
    static readonly JavaScriptSerializer Json = new JavaScriptSerializer();

    static T Get<T>(IAsyncOperation<T> op)
    {
        while (op.Status == AsyncStatus.Started) Thread.Sleep(3);
        return op.GetResults();
    }
    static StorageFile Open(string path) => Get(StorageFile.GetFileFromPathAsync(path));
    static StorageFile Make(string path) =>
        Get(Get(StorageFolder.GetFolderFromPathAsync(Path.GetDirectoryName(path)))
            .CreateFileAsync(Path.GetFileName(path), CreationCollisionOption.ReplaceExisting));
    static double N(Map m, string key, double other = 0) =>
        m.TryGetValue(key, out object v) && v != null ? Convert.ToDouble(v) : other;
    static string S(Map m, string key) => m.TryGetValue(key, out object v) && v != null ? v.ToString() : "";
    static TimeSpan Sec(double s) => TimeSpan.FromSeconds(Math.Max(0, s));

    /// Old graphics drivers fail at this and say nothing: the processor does it on every PC.
    static MediaTranscoder Coder() => new MediaTranscoder { HardwareAccelerationEnabled = false };

    static void Run(PrepareTranscodeResult ready)
    {
        if (!ready.CanTranscode) throw new IOException("this kind of file cannot be made here (" + ready.FailureReason + ")");
        var go = ready.TranscodeAsync();
        double told = -1;
        go.Progress = (a, done) =>
        {
            if (done - told < 4) return;
            told = done;
            lock (Json) { Console.Out.WriteLine("{\"done\":" + (int)done + "}"); Console.Out.Flush(); }
        };
        while (go.Status == AsyncStatus.Started) Thread.Sleep(15);
        go.GetResults();
    }

    static Map Look(string path)
    {
        var clip = Get(MediaClip.CreateFromFileAsync(Open(path)));
        var p = clip.GetVideoEncodingProperties();
        return new Map { ["seconds"] = clip.OriginalDuration.TotalSeconds, ["w"] = p.Width, ["h"] = p.Height,
                         ["sound"] = clip.EmbeddedAudioTracks.Count > 0 };
    }

    static void Sound(string path, string to)
    {
        string kind = Path.GetExtension(to).ToLowerInvariant();
        MediaEncodingProfile p;
        if (kind == ".wav") { p = MediaEncodingProfile.CreateWav(AudioEncodingQuality.Low); p.Audio = AudioEncodingProperties.CreatePcm(16000, 1, 16); }
        else if (kind == ".mp3") p = MediaEncodingProfile.CreateMp3(AudioEncodingQuality.High);
        else p = MediaEncodingProfile.CreateM4a(AudioEncodingQuality.High);
        Run(Get(Coder().PrepareFileTranscodeAsync(Open(path), Make(to), p)));
    }

    static void Frame(string path, double at, string to)
    {
        var all = new MediaComposition();
        all.Clips.Add(Get(MediaClip.CreateFromFileAsync(Open(path))));
        var p = all.Clips[0].GetVideoEncodingProperties();
        using (var shot = Get(all.GetThumbnailAsync(Sec(Math.Min(at, all.Duration.TotalSeconds - .05)), (int)p.Width, (int)p.Height,
                                                     VideoFramePrecision.NearestFrame)))
        using (var file = File.Create(to))
        {
            var reader = new Windows.Storage.Streams.DataReader(shot.GetInputStreamAt(0));
            var wait = reader.LoadAsync((uint)shot.Size);
            while (wait.Status == AsyncStatus.Started) Thread.Sleep(3);
            var bytes = new byte[shot.Size];
            reader.ReadBytes(bytes);
            file.Write(bytes, 0, bytes.Length);
        }
    }

    static void Render(Map plan)
    {
        uint w = (uint)N(plan, "w", 1280), h = (uint)N(plan, "h", 720);
        double volume = N(plan, "volume", 1);
        var all = new MediaComposition();
        var filled = new MediaOverlayLayer();
        foreach (Map one in (IEnumerable)plan["clips"])
        {
            var file = Open(S(one, "path"));
            MediaClip clip;
            if (S(one, "picture") == "True") clip = Get(MediaClip.CreateFromImageFileAsync(file, Sec(N(one, "to") - N(one, "from"))));
            else
            {
                clip = Get(MediaClip.CreateFromFileAsync(file));
                double length = clip.OriginalDuration.TotalSeconds, from = Math.Min(N(one, "from"), length - .05), to = N(one, "to", length);
                if (from > 0) clip.TrimTimeFromStart = Sec(from);
                if (to > from && to < length) clip.TrimTimeFromEnd = Sec(length - to);
                clip.Volume = volume;
            }
            if (S(plan, "fill") == "True" && S(one, "picture") != "True")
            {   // The middle of the picture fills the new shape, no black bars: it lies over an empty
                // clip, larger than the frame. (Windows' own cropping effect fails with some drivers.)
                var p = clip.GetVideoEncodingProperties();
                double pw = p.Width, ph = p.Height, k = Math.Max(w / pw, h / ph);
                filled.Overlays.Add(new MediaOverlay(clip, new Rect((w - pw * k) / 2, (h - ph * k) / 2, pw * k, ph * k), 1)
                {
                    AudioEnabled = true, Delay = all.Duration
                });
                clip = MediaClip.CreateFromColor(new Windows.UI.Color { A = 255 }, clip.TrimmedDuration);
            }
            all.Clips.Add(clip);
        }
        if (filled.Overlays.Count > 0) all.OverlayLayers.Add(filled);
        if (S(plan, "music") != "")
        {
            double end = all.Duration.TotalSeconds;
            for (double at = 0; at < end - .2;)
            {   // from the start again until the picture ends
                var track = Get(BackgroundAudioTrack.CreateFromFileAsync(Open(S(plan, "music"))));
                double length = track.OriginalDuration.TotalSeconds;
                if (length < .2) break;
                track.Delay = Sec(at);
                track.Volume = N(plan, "under", 1);
                if (at + length > end) track.TrimTimeFromEnd = Sec(at + length - end);
                all.BackgroundAudioTracks.Add(track);
                at += length;
            }
        }
        if (S(plan, "title") != "")
        {
            double shown = Math.Min(N(plan, "shown", 4), all.Duration.TotalSeconds);
            var words = Get(MediaClip.CreateFromImageFileAsync(Open(S(plan, "title")), Sec(shown)));
            var layer = new MediaOverlayLayer();
            layer.Overlays.Add(new MediaOverlay(words, new Rect(0, 0, w, h), 1));
            all.OverlayLayers.Add(layer);
        }
        var profile = MediaEncodingProfile.CreateMp4(h > 720 && w > 720 ? VideoEncodingQuality.HD1080p : VideoEncodingQuality.HD720p);
        profile.Video.Width = w;
        profile.Video.Height = h;
        var source = all.GenerateMediaStreamSource(profile);
        using (var to = Get(Make(S(plan, "out")).OpenAsync(FileAccessMode.ReadWrite)))
            Run(Get(Coder().PrepareMediaStreamSourceTranscodeAsync(source, to, profile)));
    }

    static int Main()
    {
        Console.OutputEncoding = new UTF8Encoding(false);
        var input = new StreamReader(Console.OpenStandardInput(), new UTF8Encoding(false));
        Map back;
        try
        {
            var plan = Json.Deserialize<Map>(input.ReadLine());
            string op = S(plan, "op");
            back = new Map { ["ok"] = true };
            if (op == "look") back = Look(S(plan, "path"));
            else if (op == "sound") Sound(S(plan, "path"), S(plan, "out"));
            else if (op == "frame") Frame(S(plan, "path"), N(plan, "at"), S(plan, "out"));
            else Render(plan);
        }
        catch (Exception e) { back = new Map { ["error"] = (e.InnerException ?? e).Message.Trim() }; }
        lock (Json) { Console.Out.WriteLine(Json.Serialize(back)); Console.Out.Flush(); }
        return back.ContainsKey("error") ? 1 : 0;
    }
}
