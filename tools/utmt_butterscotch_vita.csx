// Data changes for the Butterscotch Vita build. The game version stays 2.3.0, unlike the YoYo Loader build.
using UndertaleModLib.Compiler;

CodeImportGroup imports = new(Data);

// One fixed view, the same one as the YoYo Loader build. Window size and full screen do nothing here and are hidden.
imports.QueueReplace("gml_GlobalScript_screen_check", @"
function screen_check()
{
    overload.full = 0;
    __view_set(2, 0, 666);
    __view_set(3, 0, 356);
    __view_set(0, 0, 3);
    __view_set(1, 0, -20);
    __view_set(13, 0, 1920);
    __view_set(14, 0, 1088);
    surface_resize(application_surface, 1920, 1088);
}
");

// Same fix as the YoYo Loader build: stats are 0 until the character screen, so this check gave an instant ending.
imports.QueueFindReplace("gml_Object_o_newgod_Alarm_3",
    "if (global.stat_doomcheck == 1)",
    "if (global.stat_doomcheck == 1 && !instance_exists(cardgod_gameintro) && !instance_exists(cardgod_character))");

// With a gamepad connected on Windows this turns on the game's controller mode, which ignores touch.
// The YoYo Loader build reports Android, so it never does. The cursor code comes from utmt_vita_shared.csx.
imports.QueueReplace("gml_Object_o_cursor_Alarm_1", "");

// The cursor and its trail, the same code as the 1.2 build (tools/yyc/make_vita12_csx.py): bigger, and without the engine's
// blinking cursor_sprite. The trail is three more draws a frame instead of objects with a shader.
foreach (string setter in new[] { "gml_Object_overload_Alarm_0", "gml_Object_overload_Mouse_53", "gml_Object_overload_Step_0", "gml_Room_menu_room_Create" })
    imports.QueueRegexFindReplace(setter, @"cursor_sprite = \d+;", "cursor_sprite = -1;");
imports.QueueReplace("gml_Object_o_cursor_Draw_75", @"
    palette_basic();
    var _size = surface_get_width(application_surface) / 480;
    var _x = (device_mouse_x_to_gui(0) / display_get_gui_width()) * surface_get_width(application_surface);
    var _y = (device_mouse_y_to_gui(0) / display_get_gui_height()) * surface_get_height(application_surface);
    if (!variable_instance_exists(id, ""trail_x1""))
    {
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
            draw_sprite_ext(s_cursor_generic, 7, trail_x3, trail_y3, _size, _size, 0, c_white, 1);
        }
        if (trail_x2 != _x || trail_y2 != _y)
        {
            draw_sprite_ext(s_cursor_generic, 4, trail_x2, trail_y2, _size, _size, 0, c_white, 1);
        }
        if (trail_x1 != _x || trail_y1 != _y)
        {
            draw_sprite_ext(s_cursor_generic, 2, trail_x1, trail_y1, _size, _size, 0, c_white, 1);
        }
    }
    trail_x3 = trail_x2;
    trail_y3 = trail_y2;
    trail_x2 = trail_x1;
    trail_y2 = trail_y1;
    trail_x1 = _x;
    trail_y1 = _y;
    draw_sprite_ext(s_cursor_generic, 0, _x, _y, _size, _size, 0, c_white, 1);
");

// L is Q and R is E. One press of Q used to end the run; here they step through the squares of the bestiary, the event
// codex and the endings, which show the page that the cursor is on.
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
    window_mouse_set(window_mouse_get_x() + (((x + 327 + (17 * (_at % 10))) - mouse_x) * window_get_width() / 666), window_mouse_get_y() + (((y + 64 + (18 * (_at div 10))) - mouse_y) * window_get_height() / 356));
}
");
// The console screen ("Logging in...") only waits between its lines.
imports.QueueFindReplace("gml_Object_oGod_console_Alarm_1", "alarm[2] = 30;", "alarm[2] = 3;");
imports.Import();

// The pages ship separately (WOH_KEEP_TEXTURES makes a file that the PC build can run) in textures.p8, so leave a 1x1 image here.
byte[] tiny = Convert.FromBase64String("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==");
if (Environment.GetEnvironmentVariable("WOH_KEEP_TEXTURES") == null)
foreach (var page in Data.EmbeddedTextures)
    page.TextureData.Image = UndertaleModLib.Util.GMImage.FromPng(tiny);
