// Vita changes to 1.2 as GML, for the functions that tools/yyc/vita12.py left empty and those that are replaced whole.
// The cursor and volume code comes from tools/utmt_prepare_loopcat_vita.csx, as in the 0.9.84 build.
using System.Linq; using UndertaleModLib.Compiler; using UndertaleModLib.Models;
CodeImportGroup imports = new(Data);

// One fixed view. Window size and full screen do nothing here and are hidden. The scanlines need the scale to be 2.
imports.QueueReplace("gml_Script_screen_check", @"
    overload.full = 0;
    global.screen_scale = 2;
    __view_set(2, 0, 666);
    __view_set(3, 0, 356);
    __view_set(0, 0, 3);
    __view_set(1, 0, -20);
    __view_set(13, 0, 1920);
    __view_set(14, 0, 1088);
    surface_resize(application_surface, 1920, 1088);
");
imports.QueueReplace("gml_Script_vita_in_setup", @"return instance_exists(cardgod_gameintro) || instance_exists(cardgod_character);");

// The game's controller mode ignores touch, so it stays off and the stick moves the mouse.
imports.QueueReplace("gml_Object_o_cursor_Alarm_1", "");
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
// The engine draws cursor_sprite at half size here and plays its dissolving frames in a loop (a blink), so vita12.py turns
// that off and the cursor is drawn here: 4x on the 1920 wide overlay, 28x36 pixels on the screen. The trail is the last
// three positions (the overlay is as large as the application surface; display_get_gui_width says otherwise) with frames 2, 4 and 7, which cover 0.8, 0.5 and 0.2 like the original trail's shader and objects.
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
imports.QueueReplace("gml_Script_vita_dpad_pressed", @"
    return gamepad_button_check_pressed(global.device, gp_padl) || gamepad_button_check_pressed(global.device, gp_padr)
        || gamepad_button_check_pressed(global.device, gp_padu) || gamepad_button_check_pressed(global.device, gp_padd);
");
imports.QueueReplace("gml_Script_options_volume", @"
    thing();
    var _old = global.volume_ini;
    new_value = clamp(round(_old * 10) + ((argument0 == ""up"") ? 1 : -1), 0, 10) / 10;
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
");
imports.QueueReplace("gml_Script_options_sfxvolume", @"
    thing();
    new_value = clamp(round(global.sfxvolume_ini * 10) + ((argument0 == ""up"") ? 1 : -1), 0, 10) / 10;
    global.sfxvolume_ini = new_value;
    audio_stop_sound(nes_roar);
    audio_play_sound_ext(nes_roar, 1, 0);
");

// Settings are saved whenever one changes. The game itself wrote them only at the end of a run.
imports.QueueReplace("gml_Script_vita_options_save", @"
    var _state = string(global.wavy_ini) + "","" + string(global.intro_ini) + "","" + string(global.mystery_tip) + "","" + string(global.askagain_ini) + "","" + string(global.volume_ini) + "","" + string(global.sfxvolume_ini) + "","" + string(global.screen_fps) + "","" + string(global.my_palette) + "","" + string(global.bit_ini) + "","" + string(global.display_math_event) + "","" + string(global.display_ui_plus) + "","" + string(global.neighbor_init) + "","" + string(global.suitcase_init) + "","" + string(global.cardpack_init) + "","" + string(global.backpack_init) + "","" + string(global.crt_init) + "","" + string(global.screen_trail);
    if (!variable_instance_exists(id, ""options_saved""))
    {
        options_saved = _state;
    }
    if (options_saved != _state)
    {
        options_saved = _state;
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
        ini_write_real(""options"", ""backpack"", global.backpack_init);
        ini_write_real(""options"", ""crt"", global.crt_init);
        ini_write_real(""options"", ""trail"", global.screen_trail);
        ini_close();
    }
");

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
            case ""backpack"": thing(); global.backpack_init = (global.backpack_init != 1); break;
            case ""crt"": thing(); global.crt_init = (global.crt_init != 1); global.scanlines_enabled = 0.4 * (global.crt_init == 1); break;
            case ""trail"": thing(); global.screen_trail = (global.screen_trail != 1); break;
            case ""cardpack"": thing(); global.cardpack_init = (global.cardpack_init != 1); break;
        }
    }
";

imports.QueueReplace("gml_Script_vita_options_menu", @"
    if (options_tab == 2)
    {
        shown = """";
        vita_options_save();
        exit;
    }
    var tx = 307;
    var ty = 63;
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
            [""uiplus"", 36, 50, scrScript(93, global.LOC_hal), global.display_ui_plus == 1],
            [""math"", 36, 73, scrScript(92, global.LOC_hal), global.display_math_event == 1],
            [""pal_ask"", 36, 97, scrScript(91, global.LOC_hal), global.askagain_ini == 1],
            [""trail"", 36, 120, scrScript(90, global.LOC_hal), global.screen_trail == 1],
            [""mysteryhelp"", 110, 50, scrScript(89, global.LOC_hal), global.mystery_tip == 0],
            [""intro"", 110, 73, scrScript(88, global.LOC_hal), global.intro_ini == 0],
            [""wavy"", 110, 97, scrScript(87, global.LOC_hal), global.wavy_ini == 1],
            [""neighbor"", 110, 120, scrScript(85, global.LOC_hal), global.neighbor_init == 1],
            [""suitcase"", 184, 50, scrScript(83, global.LOC_hal), global.suitcase_init == 1],
            [""cardpack"", 184, 73, scrScript(84, global.LOC_hal), global.cardpack_init == 1],
            [""backpack"", 258, 50, scrScript(431, global.LOC_nana), global.backpack_init == 1],
            [""crt"", 258, 73, ""CRT: ON/OFF"", global.crt_init == 1]
        ];
    }
    shown = """";
    for (var _i = 0; _i < array_length(_b); _i += 1)
    {
        var _r = _b[_i];
        var _x = tx + _r[1];
        var _y = ty + _r[2];
        clickable(_x, _y, _x + 11, _y + 11, _r[0], undefined, undefined);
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
" + optionActions + @"
    vita_options_save();
    text_init(4, 16777215, 2, 0);
    draw_text(626, 174, scrScript(global.my_palette, global.LOC_pal));
    if (global.language < 1 || global.language > 3)
    {
        draw_text(625, 174, scrScript(global.my_palette, global.LOC_pal));
    }
    draw_text(626, 186, scrScript(140, global.LOC_ui) + "" "" + scrScript(29, global.LOC_ui) + "": "" + string(round(global.volume_ini * 100)) + ""%"");
    draw_text(626, 199, scrScript(141, global.LOC_ui) + "" "" + scrScript(29, global.LOC_ui) + "": "" + string(round(global.sfxvolume_ini * 100)) + ""%"");
    text_init(3, 0, 1, 1);
    draw_text_hext(536, (234 + global.newvalign[0]) - 2, shown, sep, 170);
");

// The same page inside a run.
imports.QueueReplace("gml_Script_vita_options_run", @"
    draw_set_color(c_white);
    draw_rectangle(x + 27, 118, x + 108, 189, false);
    draw_rectangle(x + 107, 44, x + 151, 189, false);
    draw_sprite_part(sprite_index, 8, 27, 142, 82, 23, x + 27, 118);
    draw_sprite_part(sprite_index, 8, 27, 166, 56, 23, x + 27, 142);
    draw_sprite_part(sprite_index, 8, 108, 119, 43, 21, x + 108, 47);
    draw_sprite_part(sprite_index, 8, 108, 167, 43, 21, x + 108, 71);
    var _music = scrScript(140, global.LOC_ui) + "" "";
    var _sfx = scrScript(141, global.LOC_ui) + "" "";
    // name, x, y, label, checked
    var _b = [
        [""voldown"", 56, 51, _music + scrScript(10, global.LOC_ui), false],
        [""volup"", 69, 51, _music + scrScript(11, global.LOC_ui), false],
        [""sfxvoldown"", 56, 75, _sfx + scrScript(10, global.LOC_ui), false],
        [""sfxvolup"", 69, 75, _sfx + scrScript(11, global.LOC_ui), false],
        [""math"", 56, 99, scrScript(92, global.LOC_hal), global.display_math_event == 1],
        [""uiplus"", 137, 51, scrScript(93, global.LOC_hal), global.display_ui_plus == 1],
        [""backpack"", 137, 75, scrScript(431, global.LOC_nana), global.backpack_init == 1],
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
            clickable(_r[1], _r[2], _r[1] + 11, _r[2] + 11, _r[0], 512, 0);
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
" + optionActions + @"
    vita_options_save();
    text_init(3, 0, 1, 1);
    draw_text_hext(x + 78, 238 + global.newvalign[2], shown, sep, 150);
    text_init(3, 0, 2, 0);
    draw_text(x + 156, 188, scrScript(global.my_palette, global.LOC_pal));
    draw_text(x + 156, 198, _music + scrScript(29, global.LOC_ui) + "": "" + string(round(global.volume_ini * 100)) + ""%"");
    draw_text(x + 156, 210, _sfx + scrScript(29, global.LOC_ui) + "": "" + string(round(global.sfxvolume_ini * 100)) + ""%"");
");
imports.Import();

// Only existing functions and variables may be named: a wrong name would compile into a call that fails in the game.
foreach (string n in new[] { "screen_check", "options_volume", "options_sfxvolume", "vita_options_menu", "vita_options_run", "vita_options_save", "vita_dpad_pressed", "vita_in_setup" })
    foreach (var i in Data.Code.ByName("gml_Script_" + n).Instructions)
        if (i.Kind == UndertaleInstruction.Opcode.CallV || i.Kind == UndertaleInstruction.Opcode.Call && i.ValueFunction.Name.Content is string f && !f.StartsWith("gml_Script_") && !Data.BuiltinList.Functions.ContainsKey(f) && !f.StartsWith("@@"))
            Console.WriteLine($"Q BAD call in {n}: {i}");
Console.WriteLine("Q vita functions compiled; variables " + Data.Variables.Count);
