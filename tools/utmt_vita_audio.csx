// Vita audio. The desktop data keeps every sound as raw PCM (266 MB in the main file
// and 67 MB in audiogroup1.dat), all of which was unpacked at launch. Sounds of five
// seconds or more become external files that the runner streams; the build converts
// the exported WAV files to OGG. Short effects stay in memory. Every sound moves to
// the default group, so no separate group file has to be loaded.
using System;
using System.IO;
using System.Linq;
using System.Text;
using UndertaleModLib.Compiler;
using UndertaleModLib.Util;

EnsureDataLoaded();

const double StreamSeconds = 5;
string groupPath = Environment.GetEnvironmentVariable("WOH_VITA_AUDIO_GROUP");
string exportPath = Environment.GetEnvironmentVariable("WOH_VITA_AUDIO_EXPORT");
if (String.IsNullOrWhiteSpace(groupPath) || !File.Exists(groupPath))
    throw new Exception("WOH_VITA_AUDIO_GROUP does not name audiogroup1.dat");
if (String.IsNullOrWhiteSpace(exportPath))
    throw new Exception("WOH_VITA_AUDIO_EXPORT is not set");
Directory.CreateDirectory(exportPath);

UndertaleData groupData;
using (var stream = new FileStream(groupPath, FileMode.Open, FileAccess.Read))
    groupData = UndertaleIO.Read(stream);

int builtinGroup = Data.GetBuiltinSoundGroupID();
var defaultGroup = Data.Sounds.First(s => s.GroupID == builtinGroup).AudioGroup;
var kept = new System.Collections.Generic.List<UndertaleEmbeddedAudio>();
int streamed = 0;
foreach (var sound in Data.Sounds)
{
    if (sound == null)
        continue;
    if (sound.AudioID >= 0)
    {
        var source = sound.GroupID == builtinGroup ? Data.EmbeddedAudio
            : sound.GroupID == 1 ? groupData.EmbeddedAudio
            : throw new Exception($"Unsupported audio group: {sound.Name.Content}");
        byte[] data = source[sound.AudioID].Data;
        string magic = Encoding.ASCII.GetString(data, 0, 4);
        if (magic != "RIFF" && magic != "OggS")
            throw new Exception($"Unsupported sound format: {sound.Name.Content}");
        // Bytes 28-31 of these plain WAV files hold the byte rate.
        bool stream = magic == "OggS"
            || data.Length / (double)BitConverter.ToInt32(data, 28) >= StreamSeconds;
        if (stream)
        {
            string stem = sound.Name.Content;
            File.WriteAllBytes(
                Path.Combine(exportPath, stem + (magic == "OggS" ? ".ogg" : ".wav")), data);
            // Same shape as the game's own external sounds (nes_candle.ogg).
            sound.File = Data.Strings.MakeString(stem + ".ogg");
            sound.Type = Data.Strings.MakeString(".ogg");
            sound.Flags = UndertaleSound.AudioEntryFlags.Regular;
            sound.AudioFile = null;
            sound.AudioID = -1;
            streamed++;
        }
        else
        {
            var audio = new UndertaleEmbeddedAudio { Data = data };
            kept.Add(audio);
            sound.AudioFile = audio;
            sound.AudioID = kept.Count - 1;
        }
    }
    sound.GroupID = builtinGroup;
    sound.AudioGroup = defaultGroup;
}
Data.EmbeddedAudio.Clear();
foreach (var audio in kept)
    Data.EmbeddedAudio.Add(audio);

// The group is gone, so nothing may load it or wait for it. (tools/yyc/vita12.py does this for 1.2.)
if (Data.GeneralInfo.Major < 2023)
{
CodeImportGroup imports = new(Data)
{
    MainThreadAction = MainThreadAction,
    ThrowOnNoOpFindReplace = true
};
foreach (string name in new[] {
    "gml_Object_o_newgod_Create_0", "gml_Object_omenu_front_Create_0", "gml_Room_menu_room_Create" })
    imports.QueueFindReplace(name, "audio_group_load(audiogroup_kyofo);", "");
imports.Import();
}

ScriptMessage($"{streamed} streamed sounds, {kept.Count} kept in memory");
