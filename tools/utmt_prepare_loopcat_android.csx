using UndertaleModLib.Compiler;

// Loop Cat 1.1.2 ships a GameMaker 2022.5 VM runner. Re-serialize the
// World of Horror 2.3.2 data using that format so version-gated records
// (notably FONT's Ascender field) match what the runner reads.
Data.SetGMS2Version(2022, 5, 0, 0);

// Windows compiler blobs can have odd byte lengths, which leaves subsequent
// SHDR records unaligned. The ARMv7 runner performs aligned word loads. Keep
// the GLES/GLSL source but drop every platform-native blob before serialization
// so the writer repacks each shader record safely.
foreach (var shader in Data.Shaders)
{
    shader.HLSL11_VertexData.IsNull = true;
    shader.HLSL11_VertexData.Data = null;
    shader.HLSL11_PixelData.IsNull = true;
    shader.HLSL11_PixelData.Data = null;
    shader.PSSL_VertexData.IsNull = true;
    shader.PSSL_VertexData.Data = null;
    shader.PSSL_PixelData.IsNull = true;
    shader.PSSL_PixelData.Data = null;
    shader.Cg_PSVita_VertexData.IsNull = true;
    shader.Cg_PSVita_VertexData.Data = null;
    shader.Cg_PSVita_PixelData.IsNull = true;
    shader.Cg_PSVita_PixelData.Data = null;
    shader.Cg_PS3_VertexData.IsNull = true;
    shader.Cg_PS3_VertexData.Data = null;
    shader.Cg_PS3_PixelData.IsNull = true;
    shader.Cg_PS3_PixelData.Data = null;
}

// The original dynamic palette loop can hang Qualcomm GLES drivers. Use the
// exact bounded, alpha-aware implementation validated on the Android runner.
var paletteShader = Data.Shaders.ByName("shd_pal_swapper");
if (paletteShader == null)
    throw new Exception("Missing shd_pal_swapper");
string paletteFragment = @"
varying vec2 v_vTexcoord;
varying vec4 v_vColour;

uniform sampler2D palette_texture;
uniform vec2 texel_size;
uniform vec4 palette_UVs;
uniform float palette_index;

void main()
{
    vec4 source = texture2D(gm_BaseTexture, v_vTexcoord);
    DoAlphaTest(source);

    float output_x = palette_UVs.x + texel_size.x * palette_index;
    vec4 key0 = vec4(1.0, 1.0, 1.0, 1.0);
    vec4 key1 = vec4(0.0, 0.0, 0.0, 1.0);
    vec4 key2 = vec4(1.0, 0.2509804, 1.0, 1.0);
    vec4 key3 = vec4(0.7529412, 0.0, 0.7529412, 1.0);
    vec4 key4 = vec4(0.2509804, 1.0, 1.0, 1.0);

    if (distance(source, key0) <= 0.025)
        source = texture2D(palette_texture, vec2(output_x, palette_UVs.y));
    else if (distance(source, key1) <= 0.025)
        source = texture2D(palette_texture, vec2(output_x, palette_UVs.y + texel_size.y));
    else if (distance(source, key2) <= 0.025)
        source = texture2D(palette_texture, vec2(output_x, palette_UVs.y + texel_size.y * 2.0));
    else if (distance(source, key3) <= 0.025)
        source = texture2D(palette_texture, vec2(output_x, palette_UVs.y + texel_size.y * 3.0));
    else if (distance(source, key4) <= 0.025)
        source = texture2D(palette_texture, vec2(output_x, palette_UVs.y + texel_size.y * 4.0));

    gl_FragColor = source * v_vColour;
}
";
paletteShader.GLSL_ES_Fragment = Data.Strings.MakeString(paletteFragment);
paletteShader.GLSL_Fragment = Data.Strings.MakeString(paletteFragment);

// The Android donor has no Steamworks runner extension. Remove every
// reachable Steamworks call while preserving the game's normal offline path.
CodeImportGroup imports = new(Data)
{
    MainThreadAction = MainThreadAction
};

imports.QueueReplace("gml_GlobalScript__steam_init", @"
function _steam_init()
{
    global.steam_api = 0;
}
");

imports.QueueReplace("gml_GlobalScript__steam_welcome", @"
function _steam_welcome()
{
    global.steam_api = 0;
}
");

// Keep each native string read below the Vita thread's remaining stack space,
// then split complete lines and fields with native string searches. The game
// passes an unused mathematical-f quote sentinel, so pipe characters are the
// only field separators in these localization resources.
imports.QueueReplace("gml_GlobalScript_scrCsv_to_grid_new", @"
function scrCsv_to_grid_new()
{
    if (argument_count < 1 || argument_count > 5)
    {
        show_error(""Incorrect number of arguments ("" + string(argument_count) + "")"", true);
        return -1;
    }

    var filename = string(argument0);
    var delimiter = (argument_count > 2) ? string(argument2) : "","";
    if (string_length(delimiter) != 1)
    {
        show_error(""Delimiters must be one character"", true);
        return -1;
    }

    var source_buffer = buffer_load(filename);
    if (source_buffer < 0)
    {
        show_debug_message(""Unable to load localization table: "" + filename);
        return -1;
    }

    var source_size = buffer_get_size(source_buffer);
    var source_offset = 0;
    if (source_size >= 3
        && buffer_peek(source_buffer, 0, buffer_u8) == 239
        && buffer_peek(source_buffer, 1, buffer_u8) == 187
        && buffer_peek(source_buffer, 2, buffer_u8) == 191)
    {
        source_offset = 3;
    }

    var grid = ds_grid_create(1, 1);
    ds_grid_set(grid, 0, 0, """");
    var row_index = 0;
    var max_width = 1;
    var pending = """";

    while (source_offset < source_size || pending != """")
    {
        if (source_offset < source_size)
        {
            var chunk_end = min(source_offset + 256, source_size);
            if (chunk_end < source_size)
            {
                while (chunk_end > source_offset
                    && (buffer_peek(source_buffer, chunk_end, buffer_u8) & 192) == 128)
                {
                    chunk_end -= 1;
                }
            }
            if (chunk_end <= source_offset)
            {
                chunk_end = min(source_offset + 256, source_size);
            }
            pending += file_ini_string_reader_sub(source_buffer, source_offset, chunk_end);
            source_offset = chunk_end;
        }
        else
        {
            pending += ""\n"";
        }

        var newline_pos = string_pos(""\n"", pending);
        while (newline_pos > 0)
        {
            var line = string_copy(pending, 1, newline_pos - 1);
            pending = string_delete(pending, 1, newline_pos);
            if (string_length(line) > 0
                && string_char_at(line, string_length(line)) == ""\r"")
            {
                line = string_delete(line, string_length(line), 1);
            }

            var column_count = 1;
            var count_tail = line;
            var separator_pos = string_pos(delimiter, count_tail);
            while (separator_pos > 0)
            {
                column_count += 1;
                count_tail = string_delete(count_tail, 1, separator_pos);
                separator_pos = string_pos(delimiter, count_tail);
            }

            var new_width = max(max_width, column_count);
            ds_grid_resize(grid, new_width, row_index + 1);
            ds_grid_set_region(grid, 0, row_index, new_width - 1, row_index, """");
            if (new_width > max_width && row_index > 0)
            {
                ds_grid_set_region(grid, max_width, 0, new_width - 1, row_index - 1, """");
            }

            var field_index = 0;
            var field_tail = line;
            separator_pos = string_pos(delimiter, field_tail);
            while (separator_pos > 0)
            {
                ds_grid_set(grid, field_index, row_index,
                    string_copy(field_tail, 1, separator_pos - 1));
                field_tail = string_delete(field_tail, 1, separator_pos);
                field_index += 1;
                separator_pos = string_pos(delimiter, field_tail);
            }
            ds_grid_set(grid, field_index, row_index, field_tail);
            max_width = new_width;
            row_index += 1;
            newline_pos = string_pos(""\n"", pending);
        }
    }

    buffer_delete(source_buffer);
    return grid;
}
");

// Restore the Android palette path. The lookup texture must use nearest
// sampling or its five rows bleed together and expose magenta/cyan key pixels.
imports.QueueReplace("gml_GlobalScript_pal_swap_init_system", @"
function pal_swap_init_system()
{
    global.Pal_Shader = 0;
    global.Pal_Texel_Size = shader_get_uniform(shd_pal_swapper, ""texel_size"");
    global.Pal_UVs = shader_get_uniform(shd_pal_swapper, ""palette_UVs"");
    global.Pal_Index = shader_get_uniform(shd_pal_swapper, ""palette_index"");
    global.Pal_Texture = shader_get_sampler_index(shd_pal_swapper, ""palette_texture"");
}
");

imports.QueueReplace("gml_GlobalScript_palette_basic", @"
function palette_basic()
{
    switch (global.bit_ini)
    {
        case 1:
            pal_swap_set(262, global.my_palette, 0);
            break;
        case 2:
            pal_swap_set(263, global.my_palette, 0);
            break;
        default:
            pal_swap_set(262, global.my_palette, 0);
    }
}
");

imports.QueueReplace("gml_GlobalScript_pal_swap_set", @"
function pal_swap_set()
{
    shader_set(global.Pal_Shader);
    var _pal_sprite = argument[0];
    var _pal_index = argument[1];
    if (!argument[2])
    {
        var tex = sprite_get_texture(_pal_sprite, 0);
        var UVs = sprite_get_uvs(_pal_sprite, 0);
        texture_set_stage(global.Pal_Texture, tex);
        gpu_set_texfilter_ext(global.Pal_Texture, 0);
        var texel_x = texture_get_texel_width(tex);
        var texel_y = texture_get_texel_height(tex);
        var texel_hx = texel_x * 0.5;
        var texel_hy = texel_y * 0.5;
        shader_set_uniform_f(global.Pal_Texel_Size, texel_x, texel_y);
        shader_set_uniform_f(global.Pal_UVs, UVs[0] + texel_hx, UVs[1] + texel_hy, UVs[2] + texel_hx, UVs[3] + texel_hy);
        shader_set_uniform_f(global.Pal_Index, _pal_index);
    }
    else
    {
        var tex = surface_get_texture(_pal_sprite);
        texture_set_stage(global.Pal_Texture, tex);
        gpu_set_texfilter_ext(global.Pal_Texture, 0);
        var texel_x = texture_get_texel_width(tex);
        var texel_y = texture_get_texel_height(tex);
        var texel_hx = texel_x * 0.5;
        var texel_hy = texel_y * 0.5;
        shader_set_uniform_f(global.Pal_Texel_Size, texel_x, texel_y);
        shader_set_uniform_f(global.Pal_UVs, texel_hx, texel_hy, 1 + texel_hx, 1 + texel_hy);
        shader_set_uniform_f(global.Pal_Index, _pal_index);
    }
}
");

imports.QueueReplace("gml_Object_omenu_front_Alarm_4", "");
imports.QueueReplace("gml_Object_omenu_front_Other_69", "");

// Keep the loading console alive while init_room is prepared. Localization is
// imported one table per frame so the Vita never spends the entire boot in one
// opaque synchronous Create event, and the active table remains visible if a
// runner incompatibility blocks a specific import.
imports.QueueReplace("gml_Object_oGod_console_Alarm_1", @"
if (global.target_platform == 0)
{
    status += 1;
    global.panstasz = 0;
    scr_systemload();
    persistent = true;
    global.vita_boot_stage = 0;
    global.vita_loc_index = 0;
    global.vita_loc_phase = 0;
    shown = ""Logging in... DONE\r\nImporting data... DONE\r\nPreparing game data..."";
    alarm[2] = 1;
}
");

imports.QueueReplace("gml_Object_oGod_console_Alarm_2", @"
if (global.vita_boot_stage == 0)
{
    global.vita_boot_stage = 1;
    room_goto(init_room);
    alarm[2] = 1;
    exit;
}

if (global.vita_loc_phase == 0)
{
    var loc_name = ""unknown"";
    if (global.vita_loc_index == 0) loc_name = ""woh_enm.jn"";
    if (global.vita_loc_index == 1) loc_name = ""woh_addy.jn"";
    if (global.vita_loc_index == 2) loc_name = ""woh_mys.jn"";
    if (global.vita_loc_index == 3) loc_name = ""woh_home.jn"";
    if (global.vita_loc_index == 4) loc_name = ""woh_ui.jn"";
    if (global.vita_loc_index == 5) loc_name = ""woh_palette.jn"";
    if (global.vita_loc_index == 6) loc_name = ""woh_event.jn"";
    if (global.vita_loc_index == 7) loc_name = ""woh_chara.jn"";
    if (global.vita_loc_index == 8) loc_name = ""woh_small.jn"";
    if (global.vita_loc_index == 9) loc_name = ""woh_comb.jn"";
    if (global.vita_loc_index == 10) loc_name = ""woh_perk.jn"";
    if (global.vita_loc_index == 11) loc_name = ""woh_chal.jn"";
    if (global.vita_loc_index == 12) loc_name = ""woh_spell.jn"";
    if (global.vita_loc_index == 13) loc_name = ""woh_ichi.jn"";
    if (global.vita_loc_index == 14) loc_name = ""woh_ni.jn"";
    shown = ""Logging in... DONE\r\nImporting data... DONE\r\nLoading ""
        + string(global.vita_loc_index + 1) + ""/15: "" + loc_name;
    global.vita_loc_phase = 1;
    alarm[2] = 1;
    exit;
}

if (global.vita_loc_index == 0) global.LOC_enm = scrCsv_to_grid_new(""language/woh_enm.jn"", 1, ""|"", ""~"");
if (global.vita_loc_index == 1) global.LOC_add = scrCsv_to_grid_new(""language/woh_addy.jn"", 1, ""|"", ""~"");
if (global.vita_loc_index == 2) global.LOC_mys = scrCsv_to_grid_new(""language/woh_mys.jn"", 1, ""|"", ""~"");
if (global.vita_loc_index == 3) global.LOC_home = scrCsv_to_grid_new(""language/woh_home.jn"", 1, ""|"", ""~"");
if (global.vita_loc_index == 4) global.LOC_ui = scrCsv_to_grid_new(""language/woh_ui.jn"", 1, ""|"", ""~"");
if (global.vita_loc_index == 5) global.LOC_pal = scrCsv_to_grid_new(""language/woh_palette.jn"", 1, ""|"", ""~"");
if (global.vita_loc_index == 6) global.LOC_evt = scrCsv_to_grid_new(""language/woh_event.jn"", 1, ""|"", ""~"");
if (global.vita_loc_index == 7) global.LOC_cha = scrCsv_to_grid_new(""language/woh_chara.jn"", 1, ""|"", ""~"");
if (global.vita_loc_index == 8) global.LOC_small = scrCsv_to_grid_new(""language/woh_small.jn"", 1, ""|"", ""~"");
if (global.vita_loc_index == 9) global.LOC_cbt = scrCsv_to_grid_new(""language/woh_comb.jn"", 1, ""|"", ""~"");
if (global.vita_loc_index == 10) global.LOC_perk = scrCsv_to_grid_new(""language/woh_perk.jn"", 1, ""|"", ""~"");
if (global.vita_loc_index == 11) global.LOC_chl = scrCsv_to_grid_new(""language/woh_chal.jn"", 1, ""|"", ""~"");
if (global.vita_loc_index == 12) global.LOC_spl = scrCsv_to_grid_new(""language/woh_spell.jn"", 1, ""|"", ""~"");
if (global.vita_loc_index == 13) global.LOC_ichi = scrCsv_to_grid_new(""language/woh_ichi.jn"", 1, ""|"", ""~"");
if (global.vita_loc_index == 14) global.LOC_ni = scrCsv_to_grid_new(""language/woh_ni.jn"", 1, ""|"", ""~"");

global.vita_loc_index += 1;
global.vita_loc_phase = 0;
if (global.vita_loc_index < 15)
{
    alarm[2] = 1;
}
else
{
    status = 3;
    shown = ""Logging in... DONE\r\nImporting data... DONE\r\nLoading game... DONE"";
    persistent = false;
    room_goto(menu_room);
}
");

imports.QueueReplace("gml_Room_init_room_Create", @"
instance_create(0, 0, overload);
global.viewgod = 1;
global.shmoopdebug = 1;
global.trailer = 0;
global.debug_extra = 0;
screen_check();
");

imports.QueueReplace("gml_Object_overload_Create_0", @"
visible = (room != init_room);
hud_up[0][1] = """";
hud_up[1][1] = """";
june = 0;
fade = 0;
immage = 0;
trailer_seen = 0;
fixx = 0;
fixy = 0;
x = 0;
y = 0;
hud_sprite = 0;
global.game_start = 0;
xx = 0;
extra_show = 0;
extra_showtimer = 15;
full = 1;
thing_pressed = """";
started = 0;
global.bright_ini = 1;
global.bit_line = 0;
global.bit_dirt = 0;
quest_name = """";
event_teraz = """";
event_max = """";
additional_quest_type = ""nothing"";
global.status_meme = 0;
global.status_prescriptionrioter = 0;
click_init();
global.display_noise = 0;
mystery_array[0] = 0;
mystery_array[1] = 0;
mystery_array[2] = 0;
mystery_array[3] = 0;
mystery_array[4] = 0;
mystery_array[5] = 0;
mystery_array[6] = 0;
mystery_array[7] = 0;
mystery_array[8] = 0;
mystery_array[9] = 0;
mystery_array[10] = 0;
mystery_array[11] = 0;
for (var vi = 0; vi < 12; vi += 1)
{
    intro_visible[vi][0] = 0;
    intro_visible[vi][1] = """";
}
");

imports.QueueReplace("gml_Object_overload_Step_0", @"
if (room == init_room)
{
    exit;
}
click_load();
xx += 0.02;
extra_showtimer -= 1;
if (extra_showtimer == 0)
{
    if (extra_show == 0)
    {
        extra_show = 1;
    }
    else
    {
        extra_show = 0;
    }
    extra_showtimer = 15;
}
if (global.device == 99)
{
    if (global.trailer == 1 && trailer_seen == 1)
    {
        if (__view_get(e__VW.WPort, 0) == __view_get(e__VW.WView, 0))
        {
            cursor_sprite = 134;
        }
        else if (__view_get(e__VW.WPort, 0) == (__view_get(e__VW.WView, 0) * 2))
        {
            cursor_sprite = 180;
        }
        else if (__view_get(e__VW.WPort, 0) == (__view_get(e__VW.WView, 0) * 3))
        {
            cursor_sprite = 135;
        }
    }
    else if (global.trailer == 0)
    {
        if (__view_get(e__VW.WPort, 0) == __view_get(e__VW.WView, 0))
        {
            cursor_sprite = 134;
        }
        else if (__view_get(e__VW.WPort, 0) == (__view_get(e__VW.WView, 0) * 2))
        {
            cursor_sprite = 180;
        }
        else if (__view_get(e__VW.WPort, 0) == (__view_get(e__VW.WView, 0) * 3))
        {
            cursor_sprite = 135;
        }
    }
    else
    {
        cursor_sprite = 227;
    }
}
else
{
    cursor_sprite = 227;
}
if (global.game_start == 1)
{
    roguelite_main();
    if (global.additional_pack[1] == 1 && global.paxdemo == 0)
    {
        ds_list_add(student_look, 38, 39, 40);
        ds_list_shuffle(student_look);
    }
    global.game_start = 0;
}
if (global.status_meme > 0 && hud_up[0][1] == """")
{
    hud_up[0][1] = ""meme demon"";
}
else if (global.status_meme > 0 && hud_up[1][1] == """" && hud_up[0][1] != ""meme demon"")
{
    hud_up[1][1] = ""meme demon"";
}
if (global.status_prescriptionrioter > 0 && hud_up[0][1] == """")
{
    hud_up[0][1] = ""rioter"";
}
else if (global.status_prescriptionrioter > 0 && hud_up[1][1] == """" && hud_up[0][1] != ""rioter"")
{
    hud_up[1][1] = ""rioter"";
}
if (instance_exists(o_newgod))
{
    if (o_newgod.endscreen == 1)
    {
        hud_sprite = 0;
    }
}

enum e__VW
{
    XView,
    YView,
    WView,
    HView,
    Angle,
    HBorder,
    VBorder,
    HSpeed,
    VSpeed,
    Object,
    Visible,
    XPort,
    YPort,
    WPort,
    HPort,
    Camera,
    SurfaceID
}
");

// The cursor trail's separate dynamic dither shader is cosmetic and remains
// disabled until it has its own bounded GLES implementation.
imports.QueueReplace("gml_Object_obj_cursortrail_Draw_0", "");
imports.Import();

// GameMaker records external/built-in calls in FUNC independently of whether
// a surviving code entry still calls them. This runner resolves every entry at
// load time, so stale Steamworks names must also be removed.
for (int index = Data.Functions.Count - 1; index >= 0; index--)
{
    string name = Data.Functions[index]?.Name?.Content;
    if (name != null && name.StartsWith("steam_"))
        Data.Functions.RemoveAt(index);
}

ScriptMessage("Prepared World of Horror for the Loop Cat 2022.5 Android runner.");
