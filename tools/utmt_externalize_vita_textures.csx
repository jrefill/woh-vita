using System;
using System.IO;
using UndertaleModLib.Models;
using UndertaleModLib.Util;

EnsureDataLoaded();

string exportDirectory = Environment.GetEnvironmentVariable("WOH_VITA_TEXTURE_EXPORT");
string markerDirectory = Environment.GetEnvironmentVariable("WOH_VITA_TEXTURE_MARKERS");
if (String.IsNullOrWhiteSpace(exportDirectory) || String.IsNullOrWhiteSpace(markerDirectory))
    throw new Exception("WOH_VITA_TEXTURE_EXPORT and WOH_VITA_TEXTURE_MARKERS must be set");

Directory.CreateDirectory(exportDirectory);
for (int i = 0; i < Data.EmbeddedTextures.Count; i++)
{
    string exported = Path.Combine(exportDirectory, $"{i}.png");
    using (FileStream stream = new(exported, FileMode.Create, FileAccess.Write))
        Data.EmbeddedTextures[i].TextureData.Image.SavePng(stream);

    string marker = Path.Combine(markerDirectory, $"{i}.png");
    if (!File.Exists(marker))
        throw new FileNotFoundException("Missing generated texture marker", marker);
    Data.EmbeddedTextures[i].TextureData.Image = GMImage.FromPng(File.ReadAllBytes(marker));
}

ScriptMessage($"Externalized {Data.EmbeddedTextures.Count} embedded texture pages");
