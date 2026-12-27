import re
src=open('tools/utmt_prepare_loopcat_vita.csx',encoding='utf8').read()
def block(a,b): i=src.index(a); return src[i:src.index(b,i)]
step=block('if (!variable_instance_exists(id, ""stick_x""))','\n");')
vol=block('    thing();\n    var _old = global.volume_ini;','\n}\n");').replace('arg0','argument0')
sfx=block('    new_value = clamp(round(global.sfxvolume_ini','\n}\n");').replace('arg0','argument0')
acts=block('    if (_hit != """")\n    {\n        switch','";\n'); 
acts=acts.replace('            case ""cardpack""','            case ""backpack"": thing(); global.backpack_init = (global.backpack_init != 1); break;\n            case ""crt"": thing(); global.crt_init = (global.crt_init != 1); global.scanlines_enabled = 0.4 * (global.crt_init == 1); break;\n            case ""trail"": thing(); global.screen_trail = (global.screen_trail != 1); break;\n            case ""cardpack""')
opts=[('wavy','wavy_ini'),('intro','intro_ini'),('mysterytip','mystery_tip'),('ask','askagain_ini'),('askagain','askagain_ini'),('volume','volume_ini'),('sfxvolume','sfxvolume_ini'),('fps','screen_fps'),('palette','my_palette'),('bit','bit_ini'),('math','display_math_event'),('uiplus','display_ui_plus'),('neighbor','neighbor_init'),('suitcase','suitcase_init'),('cardpack','cardpack_init'),('backpack','backpack_init'),('crt','crt_init'),('trail','screen_trail')]
state=' + "","" + '.join('string(global.%s)'%v for k,v in opts if k!='askagain')
writes='\n'.join('        ini_write_real(""options"", ""%s"", global.%s);'%o for o in opts)
out='''// Vita changes to 1.2 as GML, for the functions that tools/yyc/vita12.py left empty and those that are replaced whole.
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
%s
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
%s
");
imports.QueueReplace("gml_Script_options_sfxvolume", @"
    thing();
%s
");

// Settings are saved whenever one changes. The game itself wrote them only at the end of a run.
imports.QueueReplace("gml_Script_vita_options_save", @"
    var _state = %s;
    if (!variable_instance_exists(id, ""options_saved""))
    {
        options_saved = _state;
    }
    if (options_saved != _state)
    {
        options_saved = _state;
        ini_open(""save.ito"");
%s
        ini_close();
    }
");

string optionActions = @"
%s";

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
    draw_text(626, 186, scrScript(140, global.LOC_ui) + "" "" + scrScript(29, global.LOC_ui) + "": "" + string(round(global.volume_ini * 100)) + ""%%"");
    draw_text(626, 199, scrScript(141, global.LOC_ui) + "" "" + scrScript(29, global.LOC_ui) + "": "" + string(round(global.sfxvolume_ini * 100)) + ""%%"");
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
    draw_text(x + 156, 198, _music + scrScript(29, global.LOC_ui) + "": "" + string(round(global.volume_ini * 100)) + ""%%"");
    draw_text(x + 156, 210, _sfx + scrScript(29, global.LOC_ui) + "": "" + string(round(global.sfxvolume_ini * 100)) + ""%%"");
");
imports.Import();

// Only existing functions and variables may be named: a wrong name would compile into a call that fails in the game.
foreach (string n in new[] { "screen_check", "options_volume", "options_sfxvolume", "vita_options_menu", "vita_options_run", "vita_options_save", "vita_dpad_pressed", "vita_in_setup" })
    foreach (var i in Data.Code.ByName("gml_Script_" + n).Instructions)
        if (i.Kind == UndertaleInstruction.Opcode.CallV || i.Kind == UndertaleInstruction.Opcode.Call && i.ValueFunction.Name.Content is string f && !f.StartsWith("gml_Script_") && !Data.BuiltinList.Functions.ContainsKey(f) && !f.StartsWith("@@"))
            Console.WriteLine($"Q BAD call in {n}: {i}");
Console.WriteLine("Q vita functions compiled; variables " + Data.Variables.Count);
''' % (step,vol,sfx,state,writes,acts)
open('tools/yyc/vita12.csx','w',encoding='utf8',newline='\n').write(out)
