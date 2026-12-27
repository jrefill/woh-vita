// Vita text. The game's fonts are tiny bitmaps made for 666x356. Scaled to 960x544
// their one-pixel strokes land unevenly on the screen. This redraws every glyph for a
// 1920x1088 frame (twice the screen) with strokes exactly three pixels wide and high,
// so each one covers one full screen pixel plus half of the next, wherever it lands.
// ScaleX/ScaleY shrink the glyphs back, so text keeps its size and position.
using System;
using System.Collections.Generic;
using System.Linq;
using UndertaleModLib.Models;
using UndertaleModLib.Util;

EnsureDataLoaded();

const int PageSize = 4096;
const int Stroke = 3;
const double ToX = 1920.0 / 666, ToY = 1088.0 / 356;
int X(int column) => (int)Math.Floor(column * ToX + 0.5);
int Y(int row) => (int)Math.Floor(row * ToY + 0.5);

bool[,] Redraw(bool[,] source, int width, int height)
{
    var result = new bool[Y(height) + Stroke, X(width) + Stroke];
    bool On(int r, int c) => r >= 0 && r < height && c >= 0 && c < width && source[r, c];
    void Fill(int y0, int y1, int x0, int x1)
    {
        for (int y = y0; y < y1; y++)
            for (int x = x0; x < x1; x++)
                result[y, x] = true;
    }
    for (int r = 0; r < height; r++)
    for (int c = 0; c < width; c++)
    {
        if (!source[r, c])
            continue;
        int x = X(c), y = Y(r);
        bool right = On(r, c + 1), down = On(r + 1, c);
        int xEnd = (right ? X(c + 1) : x) + Stroke, yEnd = (down ? Y(r + 1) : y) + Stroke;
        Fill(y, y + Stroke, x, xEnd);
        Fill(y, yEnd, x, x + Stroke);
        if (right && down && On(r + 1, c + 1))
            Fill(y, yEnd, x, xEnd);
        foreach (int side in new[] { -1, 1 })
        {
            // A diagonal step: slide the stroke from one pixel to the next.
            if (!On(r + 1, c + side) || down || On(r, c + side))
                continue;
            int x2 = X(c + side), y2 = Y(r + 1);
            for (int k = 1; k < y2 - y; k++)
            {
                int at = (int)Math.Floor(x + (x2 - x) * (double)k / (y2 - y) + 0.5);
                Fill(y + k, y + k + Stroke, at, at + Stroke);
            }
        }
    }
    return result;
}

var page = new GMImage(PageSize, PageSize);
var texture = new UndertaleEmbeddedTexture
{
    Name = new UndertaleString("Texture " + Data.EmbeddedTextures.Count)
};
var pixelsByPage = new Dictionary<UndertaleEmbeddedTexture, (byte[] Data, int Width)>();
int penX = 0, penY = 0, rowHeight = 0, glyphCount = 0;
byte[] output = new byte[PageSize * PageSize * 4];
for (int i = 0; i < output.Length; i += 4)
    output[i] = output[i + 1] = output[i + 2] = 255;

foreach (var font in Data.Fonts)
{
    var item = font.Texture;
    if (!pixelsByPage.TryGetValue(item.TexturePage, out var input))
    {
        var image = item.TexturePage.TextureData.Image.ConvertToRawBgra();
        input = (image.GetRawImageData().ToArray(), image.Width);
        pixelsByPage[item.TexturePage] = input;
    }
    int bandTop = penY + rowHeight;
    penX = 0;
    penY = bandTop;
    rowHeight = 0;
    foreach (var glyph in font.Glyphs)
    {
        int width = glyph.SourceWidth, height = glyph.SourceHeight;
        var bits = new bool[height, width];
        for (int r = 0; r < height; r++)
        for (int c = 0; c < width; c++)
        {
            int sx = glyph.SourceX + c - item.TargetX, sy = glyph.SourceY + r - item.TargetY;
            if (sx >= 0 && sy >= 0 && sx < item.SourceWidth && sy < item.SourceHeight)
                bits[r, c] = input.Data[((item.SourceY + sy) * input.Width + item.SourceX + sx) * 4 + 3] > 127;
        }
        var redrawn = Redraw(bits, width, height);
        int newWidth = X(width) + 1, newHeight = Y(height);
        if (penX + newWidth + 2 > PageSize)
        {
            penX = 0;
            penY += rowHeight;
            rowHeight = 0;
        }
        if (penY + newHeight + 2 > PageSize)
            throw new Exception("The redrawn fonts do not fit one texture page");
        for (int r = 0; r < newHeight; r++)
        for (int c = 0; c < newWidth; c++)
            if (redrawn[r, c])
                output[((penY + r) * PageSize + penX + c) * 4 + 3] = 255;
        glyph.SourceX = (ushort)penX;
        glyph.SourceY = (ushort)(penY - bandTop);
        glyph.SourceWidth = (ushort)newWidth;
        glyph.SourceHeight = (ushort)newHeight;
        glyph.Shift = (short)X(glyph.Shift);
        glyph.Offset = (short)X(glyph.Offset);
        foreach (var kerning in glyph.Kerning)
            kerning.ShiftModifier = (short)X(kerning.ShiftModifier);
        penX += newWidth + 2;
        rowHeight = Math.Max(rowHeight, newHeight + 2);
        glyphCount++;
    }
    int bandHeight = penY + rowHeight - bandTop;
    var newItem = new UndertaleTexturePageItem
    {
        Name = new UndertaleString("PageItem " + Data.TexturePageItems.Count),
        SourceX = 0, SourceY = (ushort)bandTop,
        SourceWidth = PageSize, SourceHeight = (ushort)bandHeight,
        TargetX = 0, TargetY = 0,
        TargetWidth = PageSize, TargetHeight = (ushort)bandHeight,
        BoundingWidth = PageSize, BoundingHeight = (ushort)bandHeight,
        TexturePage = texture
    };
    Data.TexturePageItems.Add(newItem);
    font.Texture = newItem;
    font.AscenderOffset = Y(font.AscenderOffset);
    font.ScaleX = (float)(1 / ToX);
    font.ScaleY = (float)(1 / ToY);
}
output.CopyTo(page.GetRawImageData());
texture.TextureData.Image = page.ConvertToPng();
var group = Data.TextureGroupInfo[0];
texture.TextureInfo = group;
Data.EmbeddedTextures.Add(texture);
group.TexturePages.Add(new UndertaleResourceById<UndertaleEmbeddedTexture, UndertaleChunkTXTR> { Resource = texture });
ScriptMessage($"Redrew {glyphCount} glyphs, {penY + rowHeight} of {PageSize} rows used");
