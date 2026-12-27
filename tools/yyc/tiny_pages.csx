// The Vita build reads its pages from textures.bin, so the data file only keeps a 1x1 image for each.
byte[] tiny = Convert.FromBase64String("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==");
if (Environment.GetEnvironmentVariable("WOH_KEEP_TEXTURES") == null)
    foreach (var page in Data.EmbeddedTextures) page.TextureData.Image = UndertaleModLib.Util.GMImage.FromPng(tiny);
