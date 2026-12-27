// Vita variant of utmt_prepare_loopcat_android.csx (recreated 2026-12-13).
// Differs by: one final screen pass for palette and scaling, a fixed
// screen_check(), left-stick cursor and D-pad control, and a readable boot screen.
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

// The runner compiles every SHDR entry at startup, even unused ones, and vitaGL
// dereferences a null program if one fails, so keep GameMaker's own header
// (gm_BaseTexture, DoAlphaTest, precision) and replace only the body. The Android
// version of this replacement omits that header and crashed here on hardware.
//
// The atlases store the game's palette keys as white, black, two exact greys (AA and
// 55, which survive DXT compression) and the pink accent (EC A7 AE). This shader draws
// the finished frame to the screen once. It averages four frame pixels per screen pixel
// (the frame is twice the screen) after swapping each one's colour for the palette's.
// Other greys come from fades and mix the light and dark colours.
var paletteShader = Data.Shaders.ByName("shd_pal_swapper");
if (paletteShader == null)
    throw new Exception("Missing shd_pal_swapper");
UndertaleString PaletteFragment(UndertaleString original)
{
    string text = original.Content;
    int marker = text.IndexOf("#define _YY_GLSL");
    int end = marker < 0 ? -1 : text.IndexOf('\n', marker);
    if (end < 0 || !text.Substring(0, end).Contains("gm_BaseTexture"))
        throw new Exception("shd_pal_swapper has no GameMaker fragment header");
    // vitaGL maps medium precision to 16-bit floats, too coarse for pixel positions.
    return Data.Strings.MakeString(text.Substring(0, end + 1).Replace("precision mediump float", "precision highp float") + @"
varying vec2 v_vTexcoord;
varying vec4 v_vColour;

uniform vec4 woh_size;
uniform vec4 woh_light;
uniform vec4 woh_dark;
uniform vec4 woh_grey1;
uniform vec4 woh_grey2;
uniform vec4 woh_accent;

vec2 frame_pixel(vec2 pos)
{
    return texture2D(gm_BaseTexture, (floor(pos) + vec2(0.5, 0.5)) / woh_size.xy).rg;
}

void main()
{
    vec2 pos = v_vTexcoord * woh_size.xy;
    vec2 quarter = 0.25 * woh_size.zw;
    vec2 s1 = frame_pixel(pos - quarter);
    vec2 s2 = frame_pixel(pos + vec2(quarter.x, -quarter.y));
    vec2 s3 = frame_pixel(pos + vec2(-quarter.x, quarter.y));
    vec2 s4 = frame_pixel(pos + quarter);
    vec4 r = vec4(s1.x, s2.x, s3.x, s4.x);
    vec4 g = vec4(s1.y, s2.y, s3.y, s4.y);
    vec4 one = vec4(1.0, 1.0, 1.0, 1.0);
    vec4 accent = clamp((r - g) * 4.07 - 0.1 * one, 0.0, 1.0);
    vec4 light = clamp(g - 0.6549 * accent, 0.0, 1.0);
    vec4 grey1 = step(abs(light - 0.66667 * one), 0.03 * one);
    vec4 grey2 = step(abs(light - 0.33333 * one), 0.03 * one);
    light = light * (one - grey1) * (one - grey2) * (one - accent);
    vec4 quarters = vec4(0.25, 0.25, 0.25, 0.25);
    vec3 result = woh_dark.rgb
        + (woh_light.rgb - woh_dark.rgb) * dot(light, quarters)
        + (woh_grey1.rgb - woh_dark.rgb) * dot(grey1, quarters)
        + (woh_grey2.rgb - woh_dark.rgb) * dot(grey2, quarters)
        + (woh_accent.rgb - woh_dark.rgb) * dot(accent, quarters);
    gl_FragColor = vec4(result, 1.0);
}
");
}
paletteShader.GLSL_ES_Fragment = PaletteFragment(paletteShader.GLSL_ES_Fragment);
paletteShader.GLSL_Fragment = PaletteFragment(paletteShader.GLSL_Fragment);

// The Android donor has no Steamworks runner extension. Remove every
// reachable Steamworks call while preserving the game's normal offline path.
CodeImportGroup imports = new(Data)
{
    MainThreadAction = MainThreadAction,
    ThrowOnNoOpFindReplace = true  // otherwise an edit that matches nothing is skipped silently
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

// tools/woh_vita_build.py splits the language files into cells beforehand, because doing it
// here took most of the start. Each file is a mark, the grid's size, and then for every row
// the number of its cells and their texts. One short text is read at a time: a large native
// string read overflowed the runner's stack.
imports.QueueReplace("gml_GlobalScript_scrCsv_to_grid_new", @"
function scrCsv_to_grid_new()
{
    var _file = string(argument0);
    var _buffer = buffer_load(_file);
    if (_buffer < 0 || buffer_read(_buffer, buffer_u16) != 19031)
    {
        show_error(""Unable to load localization table: "" + _file, true);
        return -1;
    }
    var _width = buffer_read(_buffer, buffer_u16);
    var _height = buffer_read(_buffer, buffer_u16);
    var _grid = ds_grid_create(_width, _height);
    ds_grid_clear(_grid, """");
    for (var _y = 0; _y < _height; _y += 1)
    {
        var _cells = buffer_read(_buffer, buffer_u8);
        for (var _x = 0; _x < _cells; _x += 1)
        {
            ds_grid_set(_grid, _x, _y, buffer_read(_buffer, buffer_string));
        }
    }
    buffer_delete(_buffer);
    return _grid;
}
");

// Vita: the palette is applied to the finished frame (object191 below), so the
// game's own per-draw palette switching has nothing to do.
imports.QueueReplace("gml_GlobalScript_pal_swap_init_system", @"
function pal_swap_init_system()
{
    global.Pal_Shader = -1;
    global.Pal_Texel_Size = -1;
    global.Pal_UVs = -1;
    global.Pal_Index = -1;
    global.Pal_Texture = -1;
}
");

imports.QueueReplace("gml_GlobalScript_pal_swap_set", @"
function pal_swap_set()
{
}
");

// object191 is an unused leftover with an empty Post Draw event. Make it the
// persistent object that draws the finished frame. Colours are rows 0, 1 and 4 of
// pal_sprite_1bit. The greys are rows 2 and 3 of pal_sprite_2bit; the one-bit option
// shows both as the light colour, as pal_sprite_1bit does.
var screenObject = Data.GameObjects.ByName("object191");
screenObject.Visible = true;
screenObject.Persistent = true;
screenObject.Sprite = null; // it has no Draw event, so its sprite would be drawn
imports.QueueReplace("gml_Object_object191_Create_0", @"
application_surface_draw_enable(false);
trail_on = 0;
ticks = 0;
held = 0;
for (var _i = 0; _i <= 80; _i += 1)
{
    trophy_sent[_i] = 0;
}
u_size = shader_get_uniform(shd_pal_swapper, ""woh_size"");
u_light = shader_get_uniform(shd_pal_swapper, ""woh_light"");
u_dark = shader_get_uniform(shd_pal_swapper, ""woh_dark"");
u_accent = shader_get_uniform(shd_pal_swapper, ""woh_accent"");
u_grey1 = shader_get_uniform(shd_pal_swapper, ""woh_grey1"");
u_grey2 = shader_get_uniform(shd_pal_swapper, ""woh_grey2"");
pal_grey1 = [16728319, 12632256, 11108478, 11053491, 10457487, 11981762, 3951884, 12171120, 10724007, 9539997, 11492798, 9842220, 12368315, 12224920, 9710171, 10854790, 7504157, 11280148, 12226683, 10384960, 5636095, 12169381, 11837548, 10321775, 5787501, 733796, 9351629, 7758402, 11629404, 14330486, 6855055, 8625566, 9999498, 13158590, 3553332, 16568453, 15352667, 14165330, 11025715, 16766986, 13401387, 9984328, 2596497, 9191497, 15154522, 7099984, 8417857, 12798771, 3751228, 8167348, 6315083, 8150875, 14635784, 15558243, 5999706, 11575648, 13471099, 13612181, 15841286, 16213924, 6515325, 11237725, 8690822];
pal_grey2 = [12583104, 8421504, 7550270, 8224655, 7496803, 9550528, 5334800, 9671268, 10724007, 9539997, 9522594, 7023663, 10132646, 10058895, 6956356, 8157545, 4874532, 11280148, 11173996, 9333306, 16744703, 10787729, 10520411, 6377535, 4471894, 1124420, 6980766, 3811867, 8472371, 9152081, 5273712, 3030079, 6512725, 4537145, 3553332, 11704680, 10699354, 7211808, 8095609, 16092932, 11687707, 5456517, 6529729, 13586002, 16077822, 4013107, 13753534, 5593668, 5968395, 4410974, 4341294, 5193535, 16765952, 1002625, 5857623, 5999749, 10798534, 7700868, 9597696, 16687800, 16690308, 16690308, 6982259];
pal_light = [16777215, 16777215, 16774627, 16053493, 15655136, 16449479, 7771416, 16710534, 16382457, 15461371, 14579947, 2107443, 16248802, 16031656, 16529300, 15591356, 12302866, 13771541, 15187365, 16037726, 16579836, 13879741, 13483650, 9224613, 7958162, 7309484, 15657176, 12624747, 15986670, 16514040, 13889257, 15004151, 12828327, 15133166, 9463630, 7452305, 16042149, 3962498, 11774872, 3886010, 9873042, 13467746, 15638751, 6055790, 16740214, 8297902, 13622413, 16506021, 9643550, 10150397, 10916940, 14790045, 3913208, 16753522, 13619590, 15519341, 16499856, 16108970, 16508093, 16438237, 15819356, 13089448, 11242858];
pal_dark = [0, 0, 1709604, 3290190, 2364947, 5148604, 1581061, 5197647, 1907752, 394507, 1772338, 14824233, 6317952, 6317952, 2694946, 3486772, 141616, 1118481, 7094577, 5060901, 0, 5130563, 5121301, 1848615, 2564148, 1052953, 3358551, 1312768, 1845805, 1643534, 2171682, 66048, 4603959, 2369585, 1118479, 3685942, 3490137, 462866, 4142381, 770, 922390, 2425856, 1665889, 593431, 2959145, 2434594, 2959921, 2303519, 1446157, 262658, 2960153, 4269615, 3157261, 1779244, 5579332, 4410962, 7891820, 6118250, 3157803, 10173798, 5328222, 5793413, 4150085];
pal_accent = [4259839, 15509422, 15507869, 15049128, 14783899, 15312780, 9987873, 15443300, 15246506, 14719915, 14177697, 6562865, 15179420, 15035769, 15347308, 14784901, 12746013, 13639967, 14516087, 15039564, 15378092, 13731461, 13467745, 10912375, 9714256, 11094112, 14380657, 11554368, 12872820, 13070712, 12020850, 12479863, 11622744, 12544628, 9776425, 10631213, 12868951, 10631213, 11025715, 14824233, 11687707, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0];
");
imports.QueueReplace("gml_Object_object191_Draw_77", @"
var _pal = 1;
if (variable_global_exists(""my_palette""))
{
    _pal = clamp(floor(global.my_palette), 1, 62);
}
var _w = surface_get_width(application_surface);
var _h = surface_get_height(application_surface);
gpu_set_blendenable(false);
if (shader_is_compiled(shd_pal_swapper))
{
    var _l = pal_light[_pal];
    var _d = pal_dark[_pal];
    var _a = pal_accent[_pal];
    var _g1 = _l;
    var _g2 = _l;
    if (variable_global_exists(""bit_ini"") && global.bit_ini == 2)
    {
        _g1 = pal_grey1[_pal];
        _g2 = pal_grey2[_pal];
    }
    shader_set(shd_pal_swapper);
    shader_set_uniform_f(u_size, _w, _h, _w / 960, _h / 544);
    shader_set_uniform_f(u_grey1, ((_g1 >> 16) & 255) / 255, ((_g1 >> 8) & 255) / 255, (_g1 & 255) / 255, 1);
    shader_set_uniform_f(u_grey2, ((_g2 >> 16) & 255) / 255, ((_g2 >> 8) & 255) / 255, (_g2 & 255) / 255, 1);
    shader_set_uniform_f(u_light, ((_l >> 16) & 255) / 255, ((_l >> 8) & 255) / 255, (_l & 255) / 255, 1);
    shader_set_uniform_f(u_dark, ((_d >> 16) & 255) / 255, ((_d >> 8) & 255) / 255, (_d & 255) / 255, 1);
    shader_set_uniform_f(u_accent, ((_a >> 16) & 255) / 255, ((_a >> 8) & 255) / 255, (_a & 255) / 255, 1);
    draw_surface_stretched(application_surface, 0, 0, 960, 544);
    shader_reset();
}
else
{
    draw_surface_stretched(application_surface, 0, 0, 960, 544);
}
gpu_set_blendenable(true);
");

// The intro sound started when the menu was created. On a cold start the game then
// stalled on loading art, so the picture fell behind. Load that art first, start the
// sound and the picture together once frames are steady, and keep them together.
imports.QueueFindReplace("gml_Object_omenu_front_Create_0", @"audio_play_sound(ost_introbeep, 1, 0);
audio_sound_gain(ost_introbeep, 1 * global.volume_ini, 0);", @"intro_hold = 1;
intro_frames = 0;
intro_calm = 0;
intro_from = 0;");
imports.QueuePrepend("gml_Object_omenu_front_Draw_0", @"
if (logo == 0)
{
    intro_frames += 1;
    if (intro_hold == 1)
    {
        if (intro_frames == 2)
        {
            draw_sprite(sprite_index, 14, 0, 0);
            draw_sprite(sprite_index, 11, 0, 0);
            draw_sprite(s_introtext, 0, 0, 0);
            draw_sprite(s_logotext, 0, 0, 0);
            draw_sprite(s_menu_new, 5, 0, 0);
            draw_sprite(s_menu_new, 32, 0, 0);
            draw_sprite(s_logospecial, 0, 0, 0);
            draw_sprite(s_whitefadein, 0, 0, 0);
            draw_sprite(s_kyofuvertical, 0, 50, 50);
            draw_set_color(c_black);
            draw_rectangle(-50, -50, 720, 400, false);
            draw_set_color(c_white);
        }
        if (delta_time < 50000)
        {
            intro_calm += 1;
        }
        else
        {
            intro_calm = 0;
        }
        if (intro_frames > 8 && (intro_calm >= 5 || intro_frames > 150))
        {
            audio_play_sound(ost_introbeep, 1, false);
            audio_sound_gain(ost_introbeep, 0.5 * global.volume_ini, 0);
            intro_from = get_timer();
            intro_hold = 0;
            intro_frames = 0;
        }
    }
    else
    {
        var _late = clamp(floor((get_timer() - intro_from) * 0.00003) - intro_frames, 0, 5);
        if (_late > 0)
        {
            // Repeat the picture's own frame for each one that was missed.
            intro_frames += _late;
            repeat (_late)
            {
                logo_timer -= 1;
                if (logo_timer < 1 && logo_teraz < 119)
                {
                    audio_play_sound_ext(nes_knock, 1, 0);
                    audio_sound_gain(nes_knock, min(1, 1.6 * global.sfxvolume_ini), 0);
                    logo_timer = 6 - (logo_teraz / 20);
                    logo_teraz += 1;
                    logo_x[logo_teraz] = (341 - random(150)) + random(150);
                    logo_y[logo_teraz] = (168 - random(150)) + random(150);
                    logo_text[logo_teraz] = irandom(9);
                }
            }
            text_timer += (0.3 * _late);
        }
    }
}
");
// The knock of each character is mostly low notes, which the Vita's speakers lose, and
// in step with the picture it plays under the rising tone. Favor the knock.
imports.QueueFindReplace("gml_Object_omenu_front_Draw_0", "audio_play_sound_ext(40, 1, 0);", @"audio_play_sound_ext(40, 1, 0);
            audio_sound_gain(nes_knock, min(1, 1.6 * global.sfxvolume_ini), 0);");
imports.QueueFindReplace("gml_Object_omenu_front_Draw_0", "if (level_editor == 0)", "if (level_editor == 0 && (logo != 0 || intro_hold == 0))");

imports.QueueReplace("gml_Object_omenu_front_Alarm_4", "");
imports.QueueReplace("gml_Object_omenu_front_Other_69", "");

// Keep the loading console alive while init_room is prepared, and draw a frame at least
// every 0.1 s while the localization tables load.
imports.QueueReplace("gml_Object_oGod_console_Alarm_1", @"
if (global.target_platform == 0)
{
    status += 1;
    global.panstasz = 0;
    scr_systemload();
    persistent = true;
    global.vita_boot_stage = 0;
    global.vita_loc_index = 0;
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

var _began = get_timer();
do
{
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
}
until (global.vita_loc_index >= 15 || (get_timer() - _began) > 100000);
shown = ""Logging in... DONE\r\nImporting data... DONE\r\nLoading "" + string(global.vita_loc_index) + ""/15"";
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

// init_room is 32x32 on a grey background, which magnified the loading text until
// only a few letters fitted. Give both boot rooms the same size and a black background.
foreach (string bootRoom in new[] { "init_room1", "init_room" })
{
    var room = Data.Rooms.ByName(bootRoom);
    room.Width = 512;
    room.Height = 288;
    room.BackgroundColor = 0xFF000000;
    foreach (var layer in room.Layers)
    {
        if (layer.LayerType == UndertaleRoom.LayerType.Background && layer.BackgroundData.Sprite == null)
            layer.BackgroundData.Color = 0xFF000000;
    }
}
imports.QueueReplace("gml_Object_oGod_console_Draw_0", @"
if (status == 0)
{
    shown = ""Logging in..."";
}
if (status == 1)
{
    shown = ""Logging in... DONE\r\nImporting data..."";
}
draw_set_font(font1);
global.language = 0;
draw_set_color(c_white);
draw_set_halign(fa_left);
draw_set_valign(fa_top);
draw_text(12, 10, shown);
var _done = 0;
if (variable_global_exists(""vita_loc_index""))
{
    _done = clamp(global.vita_loc_index / 15, 0, 1);
}
draw_rectangle(12, 268, 500, 276, true);
if (_done > 0)
{
    draw_rectangle(14, 270, 14 + (484 * _done), 274, false);
}
");
imports.QueueReplace("gml_Room_init_room_Create", @"
if (!instance_exists(object191))
{
    instance_create(0, 0, object191);
}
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
cursor_sprite = -1;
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

// Vita only: the handheld has one fixed 960x544 display and no desktop
// window. The game's own screen_check() sizes a window and reads the display
// size, which is meaningless under YoYo Loader. Use one fixed logical view and
// application surface instead; the runner scales that surface to the screen.
// The view matches the desktop game's: 666x356 from (3, -20). Earlier Vita builds
// used 683 from -5, which showed leftovers beyond the left and right edges. The frame
// is twice the Vita screen; utmt_vita_fonts.csx redraws the fonts for that size.
imports.QueueReplace("gml_GlobalScript_screen_check", @"
function screen_check()
{
    overload.full = 0;
    __view_set(e__VW.WView, 0, 666);
    __view_set(e__VW.HView, 0, 356);
    __view_set(e__VW.XView, 0, 3);
    __view_set(e__VW.YView, 0, -20);
    __view_set(e__VW.XPort, 0, 0);
    __view_set(e__VW.YPort, 0, 0);
    __view_set(e__VW.WPort, 0, 1920);
    __view_set(e__VW.HPort, 0, 1088);
    surface_resize(application_surface, 1920, 1088);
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

// Buttons under the cursor and fades are filled with a small tile, one draw for each. A 4x4
// tile over the whole play screen was 9216 draws and 183 ms a frame (the text before a fight).
// Draw small tiles once into a surface of about 128x128 and fill with that; same pixels.
imports.QueueReplace("gml_GlobalScript_draw_sprite_tiled_area", @"
function draw_sprite_tiled_area(arg0, arg1, arg2, arg3, arg4, arg5, arg6, arg7)
{
    var _sw = sprite_get_width(arg0);
    var _sh = sprite_get_height(arg0);
    // How far into a tile the area's corner is.
    var _px = (((arg4 - arg2) % _sw) + _sw) % _sw;
    var _py = (((arg5 - arg3) % _sh) + _sh) % _sh;
    var _right = arg6 + 1;
    var _bottom = arg7 + 1;
    var _bw = _sw;
    var _bh = _sh;
    var _surface = -1;
    if (_sw <= 32 && _sh <= 32 && ((_right - arg4) * (_bottom - arg5)) > (16 * _sw * _sh))
    {
        _bw = _sw * (128 div _sw);
        _bh = _sh * (128 div _sh);
        if (!variable_global_exists(""tile_cache""))
        {
            global.tile_cache = ds_map_create();
        }
        var _count = max(1, sprite_get_number(arg0));
        var _key = (arg0 * 1000) + (((floor(arg1) % _count) + _count) % _count);
        _surface = ds_map_find_value(global.tile_cache, _key);
        if (is_undefined(_surface) || !surface_exists(_surface))
        {
            if (ds_map_size(global.tile_cache) >= 24)
            {
                var _old = ds_map_find_first(global.tile_cache);
                while (!is_undefined(_old))
                {
                    if (surface_exists(ds_map_find_value(global.tile_cache, _old)))
                    {
                        surface_free(ds_map_find_value(global.tile_cache, _old));
                    }
                    _old = ds_map_find_next(global.tile_cache, _old);
                }
                ds_map_clear(global.tile_cache);
            }
            _surface = surface_create(_bw, _bh);
            surface_set_target(_surface);
            draw_clear_alpha(c_black, 0);
            gpu_set_blendenable(false);
            for (var _ty = 0; _ty < _bh; _ty += _sh)
            {
                for (var _tx = 0; _tx < _bw; _tx += _sw)
                {
                    draw_sprite_part(arg0, arg1, 0, 0, _sw, _sh, _tx, _ty);
                }
            }
            gpu_set_blendenable(true);
            surface_reset_target();
            ds_map_replace(global.tile_cache, _key, _surface);
        }
    }
    var _y = arg5;
    var _top = _py;
    while (_y < _bottom)
    {
        var _h = min(_bh - _top, _bottom - _y);
        var _x = arg4;
        var _left = _px;
        while (_x < _right)
        {
            var _w = min(_bw - _left, _right - _x);
            if (_surface == -1)
            {
                draw_sprite_part(arg0, arg1, _left, _top, _w, _h, _x, _y);
            }
            else
            {
                draw_surface_part(_surface, _left, _top, _w, _h, _x, _y);
            }
            _x += _w;
            _left = 0;
        }
        _y += _h;
        _top = 0;
    }
    return 0;
}
");

// The cursor and its trail, as in the Butterscotch builds: bigger, and without the runner's
// blinking cursor_sprite, which also ignored the palette. object191 draws them last, into the
// frame. The game's own trail is switched off below.
foreach (string setter in new[] { "gml_Object_overload_Alarm_0", "gml_Object_overload_Mouse_53", "gml_Room_menu_room_Create" })
    imports.QueueRegexFindReplace(setter, @"cursor_sprite = \d+;", "cursor_sprite = -1;");
screenObject.Depth = -16000;
imports.QueueReplace("gml_Object_object191_Draw_73", @"
if (instance_exists(o_cursor))
{
    // Four frame pixels for each of the sprite's; the frame is 1920x1088 for a 666x356 view.
    var _w = 666 / 480;
    var _h = (356 * 1920) / (1088 * 480);
    var _x = mouse_x;
    var _y = mouse_y;
    if (trail_on == 0)
    {
        trail_on = 1;
        trail_x1 = _x;
        trail_y1 = _y;
        trail_x2 = _x;
        trail_y2 = _y;
        trail_x3 = _x;
        trail_y3 = _y;
    }
    if (global.screen_trail == 1)
    {
        if (trail_x3 != _x || trail_y3 != _y)
        {
            draw_sprite_ext(s_cursor_generic, 7, trail_x3, trail_y3, _w, _h, 0, c_white, 1);
        }
        if (trail_x2 != _x || trail_y2 != _y)
        {
            draw_sprite_ext(s_cursor_generic, 4, trail_x2, trail_y2, _w, _h, 0, c_white, 1);
        }
        if (trail_x1 != _x || trail_y1 != _y)
        {
            draw_sprite_ext(s_cursor_generic, 2, trail_x1, trail_y1, _w, _h, 0, c_white, 1);
        }
    }
    trail_x3 = trail_x2;
    trail_y3 = trail_y2;
    trail_x2 = trail_x1;
    trail_y2 = trail_y1;
    trail_x1 = _x;
    trail_y1 = _y;
    draw_sprite_ext(s_cursor_generic, 0, _x, _y, _w, _h, 0, c_white, 1);
}
");

// Trophies and restart. The game keeps its achievements in global.achiev[row][column]: empty
// until earned, then yes, and a four-digit code once the run has ended. The loader has
// psn_unlock_trophy and remembers what is unlocked; at most one is sent per half second. The
// numbers are those of vita/trophies/0.9.84.tsv: eight columns in each of ten rows.
// L and R (Q and E) held together for 3 seconds restart the game.
imports.QueueReplace("gml_Object_object191_Step_0", @"
ticks += 1;
if ((ticks % 15) == 0 && variable_global_exists(""achiev""))
{
    var _table = global.achiev;
    if (is_array(_table) && array_length(_table) > 10)
    {
        for (var _id = 1; _id <= 80; _id += 1)
        {
            if (trophy_sent[_id] == 1)
            {
                continue;
            }
            var _row = _table[1 + ((_id - 1) div 8)];
            var _col = 1 + ((_id - 1) % 8);
            if (!is_array(_row) || array_length(_row) <= _col || !is_string(_row[_col]))
            {
                continue;
            }
            var _value = _row[_col];
            if (_value == ""yes"" || (string_length(_value) == 4 && string_digits(_value) == _value))
            {
                trophy_sent[_id] = 1;
                psn_unlock_trophy(0, _id);
                break;
            }
        }
    }
}
if (keyboard_check(ord(""Q"")) && keyboard_check(ord(""E"")))
{
    held += delta_time;
    if (held > 3000000)
    {
        held = 0;
        game_restart();
    }
}
else
{
    held = 0;
}
");

// L is Q and R is E. One press of Q used to end the run; here they step through the squares of
// the bestiary, the event codex and the endings, which show the page that the cursor is on.
// Same code as tools/utmt_butterscotch_vita.csx, but the mouse is always 960x544 here.
imports.QueueReplace("gml_Object_o_newgod_KeyPress_81", "");
imports.QueueAppend("gml_Object_omenu_front_Step_0", @"
var _turn = keyboard_check_pressed(ord(""E"")) - keyboard_check_pressed(ord(""Q""));
var _pages = 0;
if (tab == 2)
{
    if (subtab == ""enemy"")
        _pages = 4;
    if (subtab == ""events"")
        _pages = 8;
    if (subtab == ""endings"")
        _pages = 18;
}
if (_turn != 0 && _pages > 0)
{
    var _at = -1;
    for (var _p = 0; _p < _pages; _p += 1)
    {
        if (check_mousehover(319 + (17 * (_p % 10)), 56 + (18 * (_p div 10)), 335 + (17 * (_p % 10)), 72 + (18 * (_p div 10))) == 1)
            _at = _p;
    }
    if (_at == -1)
        _at = (_turn == 1) ? 0 : (_pages - 1);
    else
        _at = (_at + _turn + _pages) % _pages;
    audio_play_sound_ext(25, 1, 0);
    window_mouse_set(window_mouse_get_x() + (((x + 327 + (17 * (_at % 10))) - mouse_x) * 960 / 666), window_mouse_get_y() + (((y + 64 + (18 * (_at div 10))) - mouse_y) * 544 / 356));
}
");

// Left stick moves the cursor and the D-pad jumps to the nearest button in that
// direction. The game's own controller mode ignores touch, so this moves the mouse
// instead. YoYo Loader's keys.ini can only do this with the right stick. The loader
// never reports a button as a gamepad button once keys.ini exists, so vita/keys.ini
// maps the D-pad to F6-F9 (codes 117-120), which the game does not use.
imports.QueueReplace("gml_Object_o_cursor_Step_1", @"
if (!variable_instance_exists(id, ""stick_x""))
{
    stick_x = 0;
    stick_y = 0;
    if (window_mouse_get_x() == 0 && window_mouse_get_y() == 0)
    {
        window_mouse_set(480, 272);
    }
}
var _ax = gamepad_axis_value(0, gp_axislh);
var _ay = gamepad_axis_value(0, gp_axislv);
var _len = min(1, point_distance(0, 0, _ax, _ay));
var _mx = window_mouse_get_x();
var _my = window_mouse_get_y();
if (_len > 0.2)
{
    var _push = (_len - 0.2) / 0.8;
    var _speed = (2 + (18 * _push * _push)) * clamp(delta_time / 33333, 0.5, 3);
    stick_x += (_ax / _len) * _speed;
    stick_y += (_ay / _len) * _speed;
    var _dx = floor(stick_x);
    var _dy = floor(stick_y);
    stick_x -= _dx;
    stick_y -= _dy;
    window_mouse_set(clamp(_mx + _dx, 0, 959), clamp(_my + _dy, 0, 543));
}
else
{
    var _px = keyboard_check_pressed(120) - keyboard_check_pressed(119);
    var _py = keyboard_check_pressed(118) - keyboard_check_pressed(117);
    if (_px != 0 || _py != 0)
    {
        var _best = 1000000;
        var _tx = 0;
        var _ty = 0;
        with (obj_clickable)
        {
            var _bx = ((x + (image_xscale / 2)) - 3) * (960 / 666);
            var _by = ((y + (image_yscale / 2)) + 20) * (544 / 356);
            if (_bx >= 0 && _bx < 960 && _by >= 0 && _by < 544)
            {
                var _ahead = ((_bx - _mx) * _px) + ((_by - _my) * _py);
                var _side = abs((_bx - _mx) * _py) + abs((_by - _my) * _px);
                if (_ahead > 4 && (_ahead + (_side * 2)) < _best)
                {
                    _best = _ahead + (_side * 2);
                    _tx = _bx;
                    _ty = _by;
                }
            }
        }
        if (_best < 1000000)
        {
            window_mouse_set(round(_tx), round(_ty));
        }
    }
}
");

// The cursor trail is cosmetic and needs a dither shader. Its instances delete
// themselves in this Draw event, and o_cursor makes one every frame, so blanking
// the event alone leaked an instance per frame. Stop creating them as well.
imports.QueueReplace("gml_Object_obj_cursortrail_Draw_0", "instance_destroy();");
string cursorDraw = GetDecompiledText(Data.Code.ByName("gml_Object_o_cursor_Draw_0")).Replace("\r\n", "\n");
int trailStart = cursorDraw.IndexOf("if (global.device != 99)");
int trailEnd = cursorDraw.IndexOf("draw_self();");
if (trailStart < 0 || trailEnd < trailStart ||
    cursorDraw.IndexOf("obj_cursortrail", trailEnd) >= 0 ||
    !cursorDraw.Substring(trailStart, trailEnd - trailStart).Contains("obj_cursortrail"))
    throw new Exception("o_cursor Draw no longer matches the expected cursor trail code");
cursorDraw = cursorDraw.Remove(trailStart, trailEnd - trailStart);

// Buttons are found for the D-pad with four overlap tests per button per frame,
// but the result is only used in the frame a D-pad button is pressed.
string ReplaceOnce(string text, string find, string replacement)
{
    int at = text.IndexOf(find);
    if (at < 0 || text.IndexOf(find, at + find.Length) >= 0)
        throw new Exception("Expected exactly one: " + find);
    return text.Remove(at, find.Length).Insert(at, replacement);
}
string dpadPressed = "if (instance_exists(o_coner) && ("
    + "gamepad_button_check_pressed(global.device, gp_padl) || "
    + "gamepad_button_check_pressed(global.device, gp_padr) || "
    + "gamepad_button_check_pressed(global.device, gp_padu) || "
    + "gamepad_button_check_pressed(global.device, gp_padd)))";
imports.QueueReplace("gml_Object_o_cursor_Draw_0",
    ReplaceOnce(cursorDraw, "if (instance_exists(o_coner))", dpadPressed));
imports.QueueReplace("gml_Object_obj_clickable_Draw_0", ReplaceOnce(
    GetDecompiledText(Data.Code.ByName("gml_Object_obj_clickable_Draw_0")),
    "if (instance_exists(o_coner))", dpadPressed));

// Story text was wrapped again every frame, measuring the line after every
// letter (about 400 measurements a frame in the School Scissors classroom).
// Keep the results. The cache is emptied when text that types itself fills it.
imports.QueueReplace("gml_GlobalScript_draw_text_hext", @"
function draw_text_hext()
{
    var tX = argument[0];
    var tY = argument[1];
    var tString = argument[2];
    var tSep = argument[3];
    var tW = argument[4];
    if (!variable_global_exists(""wrap_cache""))
    {
        global.wrap_cache = ds_map_create();
    }
    var _key = string(draw_get_font()) + ""|"" + string(tW) + ""|"" + string(global.short_ini) + ""|"" + string(tString);
    var _wrapped = ds_map_find_value(global.wrap_cache, _key);
    if (is_undefined(_wrapped))
    {
        if (global.short_ini == 1)
        {
            _wrapped = string_hash_to_newline(string_wordwrap_width(tString, tW, ""#"", 1));
        }
        else
        {
            _wrapped = string_hash_to_newline(string_wordwrap_width(tString, tW, """", 0));
        }
        if (ds_map_size(global.wrap_cache) >= 256)
        {
            ds_map_clear(global.wrap_cache);
        }
        ds_map_add(global.wrap_cache, _key, _wrapped);
    }
    draw_text_ext(tX, tY, _wrapped, tSep, tW);
}
");

// The original draws every pixel row separately. The view maps 1:1 to the
// application surface, so rows with the same rounded offset look identical and
// can share one strip. Slow waves shrink most (lighthouse 288 to 19). The strips
// are kept until the wave changes: all 30 tentacles share one wave, so they need
// one calculation a frame. The view is y -20 to 336; strips far outside it are
// skipped because the tentacles slide off screen.
imports.QueueReplace("gml_GlobalScript_draw_wavy", @"
function draw_wavy(arg0, arg1, arg2, arg3, arg4, arg5, arg6)
{
    if (global.wavy_ini == 1)
    {
        var _h = sprite_get_height(arg2);
        var _w = sprite_get_width(arg2);
        var _base = 2 * floor(arg0 / 2); // even, so that round() treats halves the same
        var _part = arg0 - _base;
        if (!variable_global_exists(""wavy_h""))
        {
            global.wavy_h = -1;
            global.wavy_angle = 0;
            global.wavy_step = 0;
            global.wavy_amp = 0;
            global.wavy_part = 0;
        }
        if (global.wavy_h != _h || global.wavy_angle != arg6 || global.wavy_step != arg5 || global.wavy_amp != arg4 || global.wavy_part != _part)
        {
            global.wavy_h = _h;
            global.wavy_angle = arg6;
            global.wavy_step = arg5;
            global.wavy_amp = arg4;
            global.wavy_part = _part;
            global.wavy_row[0] = 0;
            var _angle = arg6;
            var _x = round(_part + (sin(_angle) * arg4));
            var _count = 0;
            for (var _r = 1; _r < _h; _r++)
            {
                _angle += arg5;
                var _next = round(_part + (sin(_angle) * arg4));
                if (_next != _x)
                {
                    global.wavy_x[_count] = _x;
                    _count++;
                    global.wavy_row[_count] = _r;
                    _x = _next;
                }
            }
            global.wavy_x[_count] = _x;
            _count++;
            global.wavy_row[_count] = _h;
            global.wavy_count = _count;
        }
        var _rows = global.wavy_row;
        var _offsets = global.wavy_x;
        var _start = 0;
        for (var _i = 0; _i < global.wavy_count; _i++)
        {
            var _end = _rows[_i + 1];
            if ((arg1 + _end) > -64 && (arg1 + _start) < 400)
            {
                draw_sprite_part(arg2, arg3, 0, _start, _w, _end - _start, _base + _offsets[_i], arg1 + _start);
            }
            _start = _end;
        }
    }
    if (global.wavy_ini == 0)
    {
        draw_sprite(arg2, arg3, arg0, arg1);
    }
}
");

// The tentacles moved a fixed distance per frame, so a low frame rate stretched
// a 3.4 second transition past 15 seconds. Move by elapsed time instead.
// Measured on hardware: 3369 ms in 24 steps.
imports.QueueReplace("gml_Object_tentacle_up_Step_0", @"
var _now = get_timer();
var _frames = 1;
if (variable_instance_exists(id, ""step_time""))
{
    _frames = clamp((_now - step_time) / 33333, 1, 6);
}
step_time = _now;
sinus += (0.2 * _frames);
yy += (3 * _frames);
if (yy > 450)
{
    instance_destroy();
}
");

// Stats are 0 until the character screen, so reading the story intro let this
// check set doom to 100. Only clicking Home resets it, and the School Scissors
// tutorial never does, so its first action was the doom ending.
imports.QueueFindReplace("gml_Object_o_newgod_Alarm_3",
    "if (global.stat_doomcheck == 1)",
    "if (global.stat_doomcheck == 1 && !instance_exists(cardgod_gameintro) && !instance_exists(cardgod_character))");
// Settings. Both pages took each button's box, label and flag from separate places
// that had drifted apart: swapped volume labels, boxes one pixel wide, a check mark
// that meant the opposite. Each button is one table row now. Settings that cannot do
// anything here (window size, borders, stretch, gamepad check) are gone,
// and the ones that were below them moved up.
imports.QueueReplace("gml_GlobalScript_options_volume", @"
function options_volume(arg0)
{
    thing();
    var _old = global.volume_ini;
    new_value = clamp(round(_old * 10) + ((arg0 == ""up"") ? 1 : -1), 0, 10) / 10;
    global.volume_ini = new_value;
    audio_sound_gain(woh_menu, new_value, 0);
    audio_sound_gain(ost_marsh, new_value, 0);
    // Everything else long that is playing keeps its share of the volume.
    for (var _i = 0; audio_exists(_i); _i += 1)
    {
        if (_i != woh_menu && _i != ost_marsh && audio_is_playing(_i) && audio_sound_length(_i) >= 5)
        {
            var _share = 1;
            if (_old > 0)
            {
                _share = audio_sound_get_gain(_i) / _old;
            }
            else if (_i == global.music_combat)
            {
                _share = instance_exists(parent_newcombat);
            }
            else if (_i == global.music_mystery)
            {
                _share = !instance_exists(parent_newcombat);
            }
            audio_sound_gain(_i, _share * new_value, 0);
        }
    }
}
");
imports.QueueReplace("gml_GlobalScript_options_sfxvolume", @"
function options_sfxvolume(arg0)
{
    thing();
    new_value = clamp(round(global.sfxvolume_ini * 10) + ((arg0 == ""up"") ? 1 : -1), 0, 10) / 10;
    global.sfxvolume_ini = new_value;
    audio_stop_sound(nes_roar);
    audio_play_sound_ext(nes_roar, 1, 0);
}
");

// The game wrote settings only when the town opened or a run ended.
string saveOptions = @"
    var _state = string(global.wavy_ini) + "","" + string(global.intro_ini) + "","" + string(global.mystery_tip)
        + "","" + string(global.askagain_ini) + "","" + string(global.volume_ini) + "","" + string(global.sfxvolume_ini)
        + "","" + string(global.screen_fps) + "","" + string(global.my_palette) + "","" + string(global.bit_ini)
        + "","" + string(global.display_math_event) + "","" + string(global.display_ui_plus)
        + "","" + string(global.neighbor_init) + "","" + string(global.suitcase_init) + "","" + string(global.cardpack_init) + "","" + string(global.screen_trail);
    if (options_saved != _state)
    {
        if (options_saved != """" && global.target_platform == 0)
        {
            ini_open(""save.ito"");
            ini_write_real(""options"", ""wavy"", global.wavy_ini);
            ini_write_real(""options"", ""intro"", global.intro_ini);
            ini_write_real(""options"", ""mysterytip"", global.mystery_tip);
            ini_write_real(""options"", ""ask"", global.askagain_ini);
            ini_write_real(""options"", ""askagain"", global.askagain_ini);
            ini_write_real(""options"", ""volume"", global.volume_ini);
            ini_write_real(""options"", ""sfxvolume"", global.sfxvolume_ini);
            ini_write_real(""options"", ""fps"", global.screen_fps);
            ini_write_real(""options"", ""palette"", global.my_palette);
            ini_write_real(""options"", ""bit"", global.bit_ini);
            ini_write_real(""options"", ""math"", global.display_math_event);
            ini_write_real(""options"", ""uiplus"", global.display_ui_plus);
            ini_write_real(""options"", ""neighbor"", global.neighbor_init);
            ini_write_real(""options"", ""suitcase"", global.suitcase_init);
            ini_write_real(""options"", ""cardpack"", global.cardpack_init);
            ini_write_real(""options"", ""trail"", global.screen_trail);
            ini_close();
        }
        options_saved = _state;
    }
";
imports.QueueAppend("gml_Object_omenu_front_Create_0", "options_saved = \"\";");
imports.QueueAppend("gml_Object_o_newgod_Create_0", "options_saved = \"\";");

// Shared by both pages. thing() clears thing_pressed, so the name is kept first.
string optionActions = @"
    if (_hit != """")
    {
        switch (_hit)
        {
            case ""voldown"": options_volume(""down""); break;
            case ""volup"": options_volume(""up""); break;
            case ""sfxvoldown"": options_sfxvolume(""down""); break;
            case ""sfxvolup"": options_sfxvolume(""up""); break;
            case ""pal0"": options_palette(""zero""); break;
            case ""pal-"": options_palette(""minus""); break;
            case ""pal+"": options_palette(""plus""); break;
            case ""pal1"": options_palette(""max""); break;
            case ""1bit"": thing(); global.bit_ini = 1; break;
            case ""2bit"": thing(); global.bit_ini = 2; break;
            case ""fps"": thing(); global.screen_fps = (global.screen_fps != 1); break;
            case ""math"": thing(); global.display_math_event = (global.display_math_event != 1); break;
            case ""uiplus"": thing(); global.display_ui_plus = (global.display_ui_plus != 1); break;
            case ""pal_ask"": thing(); global.askagain_ini = (global.askagain_ini != 1); break;
            case ""mysteryhelp"": thing(); global.mystery_tip = (global.mystery_tip != 1); break;
            case ""intro"": thing(); global.intro_ini = (global.intro_ini != 1); break;
            case ""wavy"": thing(); global.wavy_ini = (global.wavy_ini != 1); break;
            case ""neighbor"": thing(); global.neighbor_init = (global.neighbor_init != 1); break;
            case ""suitcase"": thing(); global.suitcase_init = (global.suitcase_init != 1); break;
            case ""trail"": thing(); global.screen_trail = (global.screen_trail != 1); break;
            case ""cardpack"": thing(); global.cardpack_init = (global.cardpack_init != 1); break;
        }
    }
";

imports.QueueReplace("gml_GlobalScript_option_tab_options", @"
function option_tab_options()
{
    palette_basic();
    var tx = 307;
    var ty = 63;
    draw_sprite(s_menu_options, options_tab, tx, ty);
    draw_set_color(c_white);
    if (options_tab == 0)
    {
        draw_rectangle(tx + 5, ty + 67, tx + 76, ty + 161, false);
        draw_rectangle(tx + 79, ty + 92, tx + 138, ty + 161, false);
        draw_sprite_part(s_menu_options, 0, 79, 139, 58, 23, tx + 5, ty + 67);
        draw_sprite_part(s_menu_options, 0, 79, 119, 45, 20, tx + 79, ty + 95);
    }
    else
    {
        draw_rectangle(tx + 79, ty + 115, tx + 126, ty + 161, false);
        draw_sprite_part(s_menu_options, 1, 79, 138, 46, 22, tx + 79, ty + 115);
    }
    text_init(7, 0, 1, 0);
    draw_text(42 + tx, 23 + ty, ""audio-visual"");
    draw_text(120 + tx, 23 + ty, ""extra"");
    if (options_tab == 0)
    {
        draw_text(43 + tx, 23 + ty, ""audio-visual"");
    }
    else
    {
        draw_text(121 + tx, 23 + ty, ""extra"");
    }
    clickable(tx + 11, ty + 6, tx + 21, ty + 16, ""ex"");
    clickable(tx + 4, ty + 22, tx + 80, ty + 36, ""tab1"");
    clickable(tx + 82, ty + 22, tx + 158, ty + 36, ""tab2"");
    // name, x, y, label, checked
    var _b;
    if (options_tab == 0)
    {
        var _music = scrScript(140, global.LOC_ui) + "" "";
        var _sfx = scrScript(141, global.LOC_ui) + "" "";
        _b = [
            [""voldown"", 36, 50, _music + scrScript(10, global.LOC_ui), false],
            [""volup"", 49, 50, _music + scrScript(11, global.LOC_ui), false],
            [""sfxvoldown"", 36, 73, _sfx + scrScript(10, global.LOC_ui), false],
            [""sfxvolup"", 49, 73, _sfx + scrScript(11, global.LOC_ui), false],
            [""pal0"", 110, 50, scrScript(21, global.LOC_ui), false],
            [""pal-"", 123, 50, scrScript(19, global.LOC_ui), false],
            [""pal+"", 136, 50, scrScript(20, global.LOC_ui), false],
            [""pal1"", 149, 50, scrScript(18, global.LOC_ui), false],
            [""1bit"", 110, 73, scrScript(16, global.LOC_ui), global.bit_ini == 1],
            [""2bit"", 123, 73, scrScript(17, global.LOC_ui), global.bit_ini == 2],
            [""fps"", 110, 97, scrScript(22, global.LOC_ui), global.screen_fps == 1]
        ];
    }
    else
    {
        _b = [
            [""uiplus"", 36, 50, ""EXTRA INFORMATION DISPLAYED: ON/OFF"", global.display_ui_plus == 1],
            [""math"", 36, 73, ""EXTRA MATH DISPLAYED: ON/OFF"", global.display_math_event == 1],
            [""pal_ask"", 36, 97, ""SKIP PALETTE CUSTOMIZATION"", global.askagain_ini == 1],
            [""mysteryhelp"", 110, 50, ""SKIP MYSTERY TUTORIAL"", global.mystery_tip == 0],
            [""intro"", 110, 73, ""SKIP PLAYTHROUGH INTRO"", global.intro_ini == 0],
            [""wavy"", 110, 97, ""WAVY EFFECT: ON/OFF"", global.wavy_ini == 1],
            [""trail"", 36, 121, ""CURSOR TRAIL: ON/OFF"", global.screen_trail == 1],
            [""neighbor"", 110, 120, ""CREEPY NEIGHBOR: ON/OFF"", global.neighbor_init == 1],
            [""suitcase"", 184, 50, ""SKIP SUITCASE SCREEN: ON/OFF"", global.suitcase_init == 1],
            [""cardpack"", 184, 73, ""SKIP CARD PACK SCREEN\r\nALL PACKS ENABLED"", global.cardpack_init == 1]
        ];
    }
    shown = """";
    for (var _i = 0; _i < array_length(_b); _i += 1)
    {
        var _r = _b[_i];
        var _x = tx + _r[1];
        var _y = ty + _r[2];
        clickable(_x, _y, _x + 11, _y + 11, _r[0]);
        if (_r[4])
        {
            draw_sprite(s_newoptionssquare, 0, _x, _y);
        }
        if (check_mousehover(_x, _y, _x + 11, _y + 11) == 1)
        {
            shown = _r[3];
        }
    }
    var _hit = string(thing_pressed);
    if (_hit == ""ex"")
    {
        thing();
        audio_play_sound_ext(25, 1, 0);
        tab = 0;
    }
    else if (_hit == ""tab1"" || _hit == ""tab2"")
    {
        thing();
        audio_play_sound_ext(25, 1, 0);
        options_tab = (_hit == ""tab2"");
    }
" + optionActions + saveOptions + @"
    text_init(7, 16777215, 2, 0);
    draw_text(626, 108, scrScript(global.my_palette, global.LOC_pal));
    draw_text(625, 108, scrScript(global.my_palette, global.LOC_pal));
    draw_text(626, 118, scrScript(140, global.LOC_ui) + "" "" + string(round(global.volume_ini * 100)) + ""%"");
    draw_text(626, 128, scrScript(141, global.LOC_ui) + "" "" + string(round(global.sfxvolume_ini * 100)) + ""%"");
    text_init(7, 0, 1, 1);
    // The box holds two lines of 170 pixels; brackets would hang into its border.
    if (string_width(shown) > 170)
    {
        shown = string_replace(string_replace(shown, ""("", ""- ""), "")"", """");
    }
    draw_text_ext(536, 238, shown, 10, 170);
}
");

// The same page inside a run. Only its part of the large drawing event is replaced.
{
    const string name = "gml_Object_o_newgod_Draw_0";
    string gml = GetDecompiledText(name).Replace("\r\n", "\n");
    int Find(string text, int from)
    {
        int at = gml.IndexOf(text, from, StringComparison.Ordinal);
        if (at < 0)
            throw new Exception($"{name}: not found: {text}");
        return at;
    }
    int from = Find("var st_voldown", Find("tab == \"OPTIONS\"", 0));
    int to = Find("}", Find("global.sfxvolume_ini", Find("var st_musicvolume", from)));
    // The labels of the last four tabs sat up to 8 pixels right of their buttons.
    string tail = gml.Substring(to);
    foreach (var (old, fixedBox) in new[] {
        ("(86, 300, 105, 319)", "(81, 300, 98, 319)"), ("(109, 300, 128, 319)", "(101, 300, 118, 319)"),
        ("(129, 300, 148, 319)", "(121, 300, 138, 319)"), ("(142, 300, 161, 319)", "(141, 300, 158, 319)") })
    {
        if (!tail.Contains("check_mousehover" + old))
            throw new Exception($"{name}: tab label not found: {old}");
        tail = tail.Replace("check_mousehover" + old, "check_mousehover" + fixedBox);
    }
    imports.QueueReplace(name, gml.Substring(0, from) + @"
    draw_set_color(c_white);
    draw_rectangle(x + 27, 118, x + 108, 189, false);
    draw_rectangle(x + 106, 44, x + 151, 166, false);
    draw_sprite_part(sprite_index, 8, 27, 142, 82, 23, x + 27, 118);
    draw_sprite_part(sprite_index, 8, 27, 166, 56, 23, x + 27, 142);
    draw_sprite_part(sprite_index, 8, 108, 119, 43, 21, x + 108, 95);
    var _music = scrScript(140, global.LOC_ui) + "" "";
    var _sfx = scrScript(141, global.LOC_ui) + "" "";
    // name, x, y, label, checked
    var _b = [
        [""voldown"", 56, 51, _music + scrScript(10, global.LOC_ui), false],
        [""volup"", 69, 51, _music + scrScript(11, global.LOC_ui), false],
        [""sfxvoldown"", 56, 75, _sfx + scrScript(10, global.LOC_ui), false],
        [""sfxvolup"", 69, 75, _sfx + scrScript(11, global.LOC_ui), false],
        [""math"", 56, 99, ""EXTRA MATH DISPLAYED: ON/OFF"", global.display_math_event == 1],
        [""uiplus"", 137, 99, ""EXTRA INFORMATION DISPLAYED: ON/OFF"", global.display_ui_plus == 1],
        [""pal0"", 56, 123, scrScript(21, global.LOC_ui), false],
        [""pal-"", 69, 123, scrScript(19, global.LOC_ui), false],
        [""pal+"", 82, 123, scrScript(20, global.LOC_ui), false],
        [""pal1"", 95, 123, scrScript(18, global.LOC_ui), false],
        [""1bit"", 56, 147, scrScript(16, global.LOC_ui), global.bit_ini == 1],
        [""2bit"", 69, 147, scrScript(17, global.LOC_ui), global.bit_ini == 2]
    ];
    shown = """";
    for (var _i = 0; _i < array_length(_b); _i += 1)
    {
        var _r = _b[_i];
        if (shut == 0)
        {
            clickable(_r[1], _r[2], _r[1] + 11, _r[2] + 11, _r[0], buttonoffx, buttonoffy);
        }
        if (_r[4])
        {
            draw_sprite(s_newoptionssquare, 0, x + _r[1], _r[2]);
        }
        if (check_mousehover(_r[1], _r[2], _r[1] + 11, _r[2] + 11) == 1)
        {
            shown = _r[3];
        }
    }
    var _hit = string(thing_pressed);
" + optionActions + saveOptions + @"
    text_init(7, 0, 1, 1);
    draw_text_ext(x + 78, 238, shown, sep, 150);
    text_init(7, 0, 2, 0);
    draw_text(x + 156, 188, scrScript(global.my_palette, global.LOC_pal));
    draw_text(x + 156, 198, _music + scrScript(29, global.LOC_ui) + "": "" + string(round(global.volume_ini * 100)) + ""%"");
    draw_text(x + 156, 208, _sfx + scrScript(29, global.LOC_ui) + "": "" + string(round(global.sfxvolume_ini * 100)) + ""%"");
    " + tail);
}

// Mods: events and enemies are read by a script library that makes each entry from a template
// array and counts on arrays being copied when written. This runner shares them, so every
// field of a mod's event held the file's last value. Make new arrays instead.
imports.QueueReplace("gml_Script_file_ini_create", @"
var _ini = array_create(7, undefined);
_ini[6] = ""="";
_ini[5] = file_ini_item_sep(""\r\n"");
_ini[4] = ds_map_create();
_ini[3] = ds_list_create();
_ini[1] = 0;
_ini[0] = 0;
file_ini_section_add_raw(_ini, """");
return _ini;
");
imports.QueueReplace("gml_Script_file_ini_section_create", @"
var _section = array_create(6, undefined);
_section[2] = ds_map_create();
_section[1] = ds_list_create();
_section[0] = argument[0];
return _section;
");
imports.QueueReplace("gml_Script_file_ini_pair_create", @"
return array_create(4, undefined);
");

// Battle intro. The two curtains moved a fixed step per frame, so they took as many
// times longer as the frame rate was lower. Give them the time that really passed.
imports.QueueReplace("gml_Object_o_curtain_Step_0", @"
y += round(8 * clamp(delta_time * 0.00003, 1, 6));
if (y > 288)
{
    instance_destroy();
}
");
foreach (string curtain in new[] { "big", "event", "menu" })
    imports.QueuePrepend($"gml_Object_o_curtain_{curtain}_Draw_0", @"
var _skip = clamp((delta_time * 0.00003) - 1, 0, 5);
if (_skip > 0.2)
{
    // The runner adds the last half step itself, which also ends the animation.
    image_index = min(image_index + (0.5 * _skip), max(image_index, image_number - 0.5));
}
");
// A stretched black shop picture pulled a whole texture page in just to paint black.
imports.QueueRegexFindReplace("gml_GlobalScript_combat_intro",
    @"draw_sprite_ext\(s_card_shop, 0, 0, 0, 1, 1, 0, (c_black|0), 1\);",
    "draw_set_color(c_black);\n    draw_rectangle(0, 0, 512, 288, false);");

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

ScriptMessage("Prepared World of Horror for the Loop Cat 2022.5 runner under YoYo Loader (Vita).");
