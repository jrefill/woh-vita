import struct
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from build_android_asset_swap import (
    DYNADITHER_SAFE_FUNCTION,
    DYNADITHER_UNSAFE_LOOKUP,
    collect_payload,
    patch_dynadither_shader,
    patch_legacy_extn_layout,
    validate_legacy_extn_layout,
)
from offline_externalize_vita_textures import bake_standard_palette
from optimize_yoyoloader_apk import compression


class BakedPaletteTests(unittest.TestCase):
    def test_standard_palette_replaces_only_exact_key_pixels(self) -> None:
        source = Image.new("RGBA", (4, 1))
        source.putdata(
            [
                (255, 64, 255, 255),
                (192, 0, 192, 255),
                (64, 255, 255, 255),
                (255, 64, 254, 255),
            ]
        )
        baked, changed = bake_standard_palette(source)

        self.assertEqual(changed, 3)
        self.assertEqual(
            list(baked.get_flattened_data()),
            [
                (255, 255, 255, 255),
                (255, 255, 255, 255),
                (236, 167, 174, 255),
                (255, 64, 254, 255),
            ],
        )

    def test_nondefault_audio_group_is_stored_for_asset_fd_access(self) -> None:
        import zipfile

        self.assertEqual(compression("assets/audiogroup1.dat"), zipfile.ZIP_STORED)


class PayloadCollectionTests(unittest.TestCase):
    def test_game_data_overrides_android_named_payload(self) -> None:
        (ROOT / "build").mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=ROOT / "build") as temporary:
            root = Path(temporary)
            original = root / "game.droid"
            replacement = root / "replacement.win"
            original.write_bytes(b"old")
            replacement.write_bytes(b"new")

            payload = collect_payload(root, replacement)

            self.assertIn((replacement, "assets/game.droid"), payload)
            self.assertNotIn((original, "assets/game.droid"), payload)


def synthetic_game_data(*, file_count: int = 1) -> bytes:
    data = bytearray(0x1C0)
    data[0:4] = b"FORM"
    struct.pack_into("<I", data, 4, len(data) - 8)
    data[8:12] = b"EXTN"
    struct.pack_into("<I", data, 12, 72)
    chunk = 16
    extension = chunk + 8
    file_record = chunk + 28
    struct.pack_into("<II", data, chunk, 1, extension)
    struct.pack_into("<IIIII", data, extension, 0, 0, 0, file_count, file_record)
    struct.pack_into("<IIIII", data, file_record, 0, 0, 0, 2, 0)
    data[88:92] = b"TAIL"
    struct.pack_into("<I", data, 92, len(data) - 96)
    return bytes(data)


class LegacyExtensionLayoutTests(unittest.TestCase):
    def test_patch_builds_pointer_lists_without_resizing_form(self) -> None:
        source = synthetic_game_data()
        patched, details = patch_legacy_extn_layout(source)
        self.assertEqual(len(patched), len(source))
        self.assertEqual(patched[88:], source[88:])
        self.assertEqual(details["fileCount"], 1)
        self.assertEqual(details["optionCount"], 0)
        self.assertEqual(details, validate_legacy_extn_layout(patched))

    def test_patch_rejects_unexpected_file_count(self) -> None:
        with self.assertRaisesRegex(ValueError, "expects one extension file"):
            patch_legacy_extn_layout(synthetic_game_data(file_count=2))


class DynaditherShaderTests(unittest.TestCase):
    def test_patch_replaces_both_shader_stages_without_resizing(self) -> None:
        unsafe = (
            b"int patCalc(float opacity, int xPos, int yPos)\r\n"
            b"{\r\nfloat value = lookup[xPos][yPos];\r\nreturn int(value);\r\n}\r\n\r\n"
        ).ljust(len(DYNADITHER_SAFE_FUNCTION) + 32, b" ")
        source = b"prefix" + unsafe + b"void main()" + unsafe + b"void main()suffix"
        patched, count = patch_dynadither_shader(source)
        self.assertEqual(count, 2)
        self.assertEqual(len(patched), len(source))
        self.assertNotIn(DYNADITHER_UNSAFE_LOOKUP, patched)
        self.assertEqual(patched.count(DYNADITHER_SAFE_FUNCTION), 2)

    def test_patch_rejects_missing_shader(self) -> None:
        with self.assertRaisesRegex(ValueError, "patCalc function was not found"):
            patch_dynadither_shader(b"FORM")


class VitaBootTransitionTests(unittest.TestCase):
    def test_prepare_script_uses_explicit_post_load_room(self) -> None:
        script = (ROOT / "tools" / "utmt_prepare_loopcat_android.csx").read_text(
            encoding="utf-8"
        )
        marker = 'imports.QueueReplace("gml_Object_oGod_console_Alarm_1"'
        self.assertIn(marker, script)
        replacement = script[script.index(marker) :]
        self.assertIn("scr_systemload();", replacement)
        self.assertIn("persistent = true;", replacement)
        self.assertIn("room_goto(init_room);", replacement)

    def test_prepare_script_loads_localization_incrementally(self) -> None:
        script = (ROOT / "tools" / "utmt_prepare_loopcat_android.csx").read_text(
            encoding="utf-8"
        )
        alarm_marker = 'imports.QueueReplace("gml_Object_oGod_console_Alarm_2"'
        room_marker = 'imports.QueueReplace("gml_Room_init_room_Create"'
        overload_marker = 'imports.QueueReplace("gml_Object_overload_Create_0"'
        self.assertIn(alarm_marker, script)
        self.assertIn(room_marker, script)
        self.assertIn(overload_marker, script)
        alarm = script[script.index(alarm_marker) : script.index(room_marker)]
        room = script[script.index(room_marker) : script.index(overload_marker)]
        overload = script[script.index(overload_marker) :]
        self.assertIn("global.vita_loc_phase", alarm)
        self.assertIn('string(global.vita_loc_index + 1) + ""/15:', alarm)
        self.assertIn("room_goto(menu_room);", alarm)
        self.assertNotIn("room_goto(menu_room);", room)
        self.assertNotIn("scrCsv_to_grid_new", overload)
        self.assertIn("visible = (room != init_room);", overload)
        self.assertIn('QueueReplace("gml_Object_overload_Step_0"', overload)
        self.assertIn("if (room == init_room)", overload)

    def test_prepare_script_uses_android_palette_fixes(self) -> None:
        script = (ROOT / "tools" / "utmt_prepare_loopcat_android.csx").read_text(
            encoding="utf-8"
        )
        palette_marker = 'imports.QueueReplace("gml_GlobalScript_pal_swap_set"'
        palette_basic_marker = 'imports.QueueReplace("gml_GlobalScript_palette_basic"'
        palette_init_marker = 'imports.QueueReplace("gml_GlobalScript_pal_swap_init_system"'
        self.assertIn(palette_marker, script)
        self.assertIn(palette_basic_marker, script)
        self.assertIn(palette_init_marker, script)
        palette = script[script.index(palette_marker) :]
        palette_setup = script[script.index(palette_init_marker) : script.index(palette_marker)]
        self.assertIn("shader_set(global.Pal_Shader)", palette)
        self.assertIn("texture_set_stage(global.Pal_Texture, tex)", palette)
        self.assertIn("gpu_set_texfilter_ext(global.Pal_Texture, 0)", palette)
        self.assertIn("shader_set_uniform_f(global.Pal_UVs", palette)
        self.assertIn("paletteShader.GLSL_ES_Fragment", script)
        self.assertIn("vec4 key4", script)
        self.assertIn("distance(source, key4) <= 0.025", script)
        self.assertNotIn("standard_accent", script)
        self.assertIn("pal_swap_set(262", palette_setup)
        self.assertIn("pal_swap_set(263", palette_setup)
        self.assertNotIn('QueueReplace("gml_GlobalScript_screen_check"', script)

    def test_prepare_script_uses_linear_localization_loader(self) -> None:
        script = (ROOT / "tools" / "utmt_prepare_loopcat_android.csx").read_text(
            encoding="utf-8"
        )
        marker = 'imports.QueueReplace("gml_GlobalScript_scrCsv_to_grid_new"'
        self.assertIn(marker, script)
        replacement = script[script.index(marker) :]
        self.assertIn("source_offset + 256", replacement)
        self.assertIn("file_ini_string_reader_sub(source_buffer", replacement)
        self.assertIn("string_pos(delimiter, field_tail)", replacement)
        self.assertNotIn("buffer_read(source_buffer, buffer_string)", replacement)
        self.assertNotIn("buffer_read(source_buffer, buffer_text)", replacement)
        self.assertNotIn("scrCsv_to_grid_new_fromstring", replacement)


if __name__ == "__main__":
    unittest.main()
