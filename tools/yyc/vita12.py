"""Vita changes to the translated 1.2 code: writes build/yyc/all12v (or WOH_YYC/all12v, for import12.csx). tools/yyc/vita12.csx then fills in the new functions.

Line patches are only used inside large functions; whole functions are replaced as GML in vita12.csx.
"""
import hashlib, os, pickle, shutil
Y = os.environ.get('WOH_YYC') or 'build/yyc'; O = Y + '/all12v'; shutil.rmtree(O, ignore_errors=True); os.makedirs(O)
P = pickle.load(open(Y + '/asm12.pkl', 'rb')); P = {n: (list(v[0]), list(v[1])) for n, v in P.items()}
NEW = ['vita_options_menu', 'vita_options_run', 'vita_options_save', 'vita_dpad_pressed', 'vita_in_setup']

# These are replaced whole: the first four by C code in the engine, the others in vita12.csx. If a new game version changes one,
# the port still does what the known version did. Hashes of the translated code in 1.2.3.1 and, where different, 1.2.3.2 and 1.2.3.4.
REPLACED = {
    'gml_Script_draw_wavy': 'c1c7bb9e6b46', 'gml_Script_draw_sprite_tiled_area': 'ff783a63959a',
    'gml_Script_string_wordwrap_width': 'f77f2b07d862', 'gml_Script_scrCsv_to_grid_new': '1f207c5c006e',
    'gml_Script_screen_check': 'c6aa72fd9436 4300432f5be1 27453246dce1', 'gml_Script_options_volume': '1c727fd42b36',
    'gml_Script_options_sfxvolume': '3a0faced2f2a', 'gml_Object_o_cursor_Alarm_1': '83e9aac51677',
    'gml_Object_o_cursor_Step_1': 'f87a3ebb3537', 'gml_Object_o_cursor_Draw_75': 'a7d68702ccc7'}
for n, known in REPLACED.items():
    if hashlib.sha256('\n'.join(P[n][0]).encode()).hexdigest()[:12] not in known.split(): print('NOTE: this game version changed %s, but the port uses its own version of it' % n, flush=True)

def patch(name, old, new, count=1):
    """Replace the only place where the lines "old" stand."""
    L = P[name][0]; at = [i for i in range(len(L)) if L[i:i + len(old)] == old]
    assert len(at) == count, (name, old, len(at))
    for i in reversed(at): L[i:i + len(old)] = new
call = lambda f: ['call.i gml_Script_%s(argc=0)' % f]

# Every sound is in the main group, so no group file is loaded.
for n in ('gml_Object_o_newgod_Create_0', 'gml_Object_omenu_front_Create_0', 'gml_Room_menu_room_Create'):
    patch(n, ['pushi.e 1', 'conv.i.v', 'call.i audio_group_load(argc=1)', 'popz.v'], [])
# Stats are 0 until the character screen, so this check gave an instant ending.
D = ['pushglb.v global.stat_doomcheck', 'pushi.e 1', 'cmp.i.v EQ']; L = P['gml_Object_o_newgod_Alarm_3'][0]; i = L.index(D[0]); skip = L[i + 3]; assert skip.startswith('bf ')
patch('gml_Object_o_newgod_Alarm_3', D + [skip], D + [skip] + call('vita_in_setup') + ['conv.v.b', 'bt ' + skip[3:]])
# vita12.csx draws the cursor and its trail (o_cursor Draw_75), so the engine's cursor stays off.
for n in P:
    L = P[n][0]
    for i, l in enumerate(L):
        if l == 'pop.v.i builtin.cursor_sprite': assert L[i - 1] in ('pushi.e 99', 'pushi.e 100', 'pushi.e 101', 'pushi.e 102', 'pushi.e 110'), (n, L[i - 1]); L[i - 1] = 'pushi.e -1'
# No objects for the cursor trail, and buttons are searched for the D-pad only when it is pressed.
C = 'gml_Object_o_cursor_Draw_0'; T = ['pushglb.v global.screen_trail', 'pushi.e 1', 'cmp.i.v EQ']; patch(C, T, [T[0], 'pushi.e 99', T[2]])
E = ['pushi.e 638', 'conv.i.v', 'call.i instance_exists(argc=1)', 'conv.v.b']; L = P[C][0]; i = L.index('call.i draw_self(argc=0)') + 2; assert L[i:i + 4] == E and L[i + 4].startswith('bf ')
L[i + 5:i + 5] = call('vita_dpad_pressed') + ['conv.v.b', L[i + 4]]
# The console screen ("Logging in...") only waits between its lines; 3 ticks each instead of 30 and 60.
for a, ticks in ((1, 30), (2, 60), (3, 60)):
    R = lambda n: ['pushi.e %d' % n, 'conv.i.v', 'pushi.e -1', 'pushi.e %d' % (a + 1), 'pop.v.v [array]self.alarm']
    patch('gml_Object_oGod_console_Alarm_%d' % a, R(ticks), R(3))
# L and R are Q and E, which turn pages in the EXTRA screens. Q's other uses go to a key that is never pressed:
# holding it ended the run, and one press on the character and loading screens reset the game.
for n, f in (('gml_Object_o_newgod_Draw_0', 'keyboard_check'), ('gml_Object_cardgod_character_Draw_0', 'keyboard_check_pressed'), ('gml_Object_o_loading_Draw_0', 'keyboard_check_pressed')):
    R = lambda key: ['pushi.e %d' % key, 'conv.i.v', 'call.i %s(argc=1)' % f]
    patch(n, R(81), R(254))
# Settings: the language tab stays as it is, the other two are drawn by vita_options_menu.
S = 'gml_Script_option_tab_options'; L = P[S][0]; i = max(k for k, l in enumerate(L) if l == 'pop.v.i global.language')
while not L[i].startswith(':['): i += 1
assert L[i + 1:i + 4] == ['pushloc.v local._v2', 'pushi.e 0', 'cmp.i.v EQ']
L[i + 1:] = call('vita_options_menu') + ['popz.v', 'exit.i']
used = {l.split(' ')[1] for l in L if l.split(' ')[0] in ('b', 'bt', 'bf')}; assert used <= {l[1:] for l in L if l[0] == ':'}, used
# The same page inside a run.
N = 'gml_Object_o_newgod_Draw_0'; L = P[N][0]; i = L.index('push.s "OPTIONS"'); end = L[i + 2]; assert end.startswith('bt ')
j = max(k for k in range(i, L.index(':' + end[3:])) if L[k] == 'pop.v.i self.clicked_exit') + 1; k = L.index(':' + end[3:]); assert L[j].startswith(':[') and L[j + 1] == 'pushglb.v global.LOC_ui'
L[j + 1:k] = call('vita_options_run') + ['popz.v']

for n in NEW: P['gml_Script_' + n] = (['exit.i'], [])
for k, (n, v) in enumerate(P.items()): open('%s/%04d.asm' % (O, k), 'w', encoding='utf8', newline='').write(n + '\nLOCALS ' + ' '.join(v[1]) + '\n' + '\n'.join(v[0]) + '\n')
print(len(P), 'functions written')
