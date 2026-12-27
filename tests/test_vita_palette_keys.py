import unittest
from io import BytesIO

from PIL import Image

from tools.offline_externalize_vita_textures import bake_palette_keys

LIGHT_GREY, DARK_GREY = (0xFF, 0x40, 0xFF, 255), (0xC0, 0, 0xC0, 255)


def decoded(image: Image.Image) -> Image.Image:
    data = BytesIO()
    image.save(data, format="DDS", pixel_format="DXT1")
    data.seek(0)
    return Image.open(data).convert("RGB")


class PaletteKeyTests(unittest.TestCase):
    def test_greys_survive_beside_white_and_black(self) -> None:
        image = Image.new("RGBA", (4, 4), (255, 255, 255, 255))
        for x in range(4):
            image.putpixel((x, 1), (0, 0, 0, 255))
            image.putpixel((x, 2), LIGHT_GREY)
            image.putpixel((x, 3), DARK_GREY)
        result = decoded(bake_palette_keys(image, "DXT1")[0])
        self.assertAlmostEqual(result.getpixel((0, 2))[1], 0xAA, delta=7)
        self.assertAlmostEqual(result.getpixel((0, 3))[1], 0x55, delta=7)

    def test_grey_a_block_cannot_hold_becomes_white(self) -> None:
        # With transparency a BC1 block has one level between white and black.
        image = Image.new("RGBA", (4, 4), (255, 255, 255, 255))
        for x in range(4):
            image.putpixel((x, 0), (0, 0, 0, 0))
            image.putpixel((x, 1), (0, 0, 0, 255))
            image.putpixel((x, 2), DARK_GREY)
        green = decoded(bake_palette_keys(image, "DXT1")[0]).getpixel((0, 2))[1]
        self.assertTrue(green > 247 or abs(green - 0x55) <= 7, green)


if __name__ == "__main__":
    unittest.main()
