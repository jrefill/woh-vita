// Writes every texture page of the open data file to WOH_PAGES/N.png
using System.IO; using System.Threading.Tasks; string dir = Environment.GetEnvironmentVariable("WOH_PAGES");
Parallel.For(0, Data.EmbeddedTextures.Count, new ParallelOptions { MaxDegreeOfParallelism = 4 }, i => { using var f = new FileStream(Path.Combine(dir, i + ".png"), FileMode.Create); Data.EmbeddedTextures[i].TextureData.Image.SavePng(f); });
Console.WriteLine("Q pages " + Data.EmbeddedTextures.Count);
foreach (var t in Data.TexturePageItems) if (t.SourceWidth == 63 && t.SourceHeight == 5 || t.SourceHeight <= 6 && t.SourceWidth > 40) Console.WriteLine($"Q small {t.SourceWidth}x{t.SourceHeight} page {Data.EmbeddedTextures.IndexOf(t.TexturePage)} at {t.SourceX},{t.SourceY}");
foreach (var g in Data.TextureGroupInfo) Console.WriteLine($"Q group {g.Name.Content} pages {g.TexturePages.Count} sprites {g.Sprites.Count}");
