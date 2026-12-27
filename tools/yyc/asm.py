"""Blocks from ir.py -> UndertaleModTool assembly text.

Operands are left on the VM stack where the original order of effects allows it, otherwise kept in locals.
"""
from ir import *
PURE = set('''abs real string floor ceil round sign sqrt sqr power sin cos tan dsin dcos degtorad radtodeg min max clamp lerp frac int64 bool chr ord
string_length string_copy string_char_at string_ord_at string_byte_at string_pos string_replace string_replace_all string_upper string_lower string_width string_height string_digits string_letters string_lettersdigits
string_delete string_insert string_repeat string_count string_format string_width_ext string_height_ext string_hash_to_newline
is_string is_real is_undefined is_array is_bool is_int64 is_numeric is_struct is_method is_ptr is_nan typeof
instance_exists instance_number instance_find instance_nearest object_get_name sprite_get_width sprite_get_height sprite_get_number sprite_get_name sprite_exists object_exists object_get_parent asset_get_index
array_length array_length_1d array_length_2d array_height_2d array_get point_distance point_direction lengthdir_x lengthdir_y make_color_rgb make_colour_rgb
variable_global_exists variable_instance_exists variable_global_get variable_instance_get keyboard_check keyboard_check_pressed mouse_check_button mouse_check_button_pressed mouse_check_button_released
ds_list_size ds_map_exists ds_list_find_value ds_map_find_value ds_grid_get ds_exists ds_grid_width ds_grid_height file_exists directory_exists room_get_name surface_exists audio_is_playing'''.split())
OPS = {'+': 'add', '-': 'sub', '*': 'mul', '/': 'div', '%': 'mod', 'div': 'rem', 'and': 'and', 'or': 'or', 'xor': 'xor', 'shl': 'shl', 'shr': 'shr'}
CMP = {'==': 'EQ', '!=': 'NEQ', '<': 'LT', '<=': 'LTE', '>': 'GT', '>=': 'GTE'}; SIGNS = {'<': {-1}, '<=': {-1, 0}, '==': {0}, '>=': {0, 1}, '>': {1}, '!=': {-1, 1}}
BINS = {'fadd': '+', 'fsub': '-', 'fmul': '*', 'fdiv': '/', '+': '+', '-': '-', 'add': '+', 'sub': '-', 'mul': '*', 'sdiv': 'div', 'udiv': 'div', 'and': 'and', 'orr': 'or', 'eor': 'xor', 'lsl': 'shl', 'asr': 'shr', 'lsr': 'shr', 'adds': '+', 'subs': '-'}
CONVS = {'fcvt', 'fcvtzs', 'scvtf', 'ucvtf', 'sxtw', 'fcvtms'}
CCOP = {'eq': '==', 'ne': '!=', 'lt': '<', 'le': '<=', 'gt': '>', 'ge': '>=', 'mi': '<', 'pl': '>=', 'ls': '<=', 'hi': '>', 'hs': '>=', 'lo': '<'}
SPECIAL = {'NewGMLArray': '@@NewGMLArray@@', 'This': '@@This@@', 'Other': '@@Other@@', 'NewGMLObject': '@@NewGMLObject@@', 'Global': '@@Global@@'}
def istemp(v): return isinstance(v, tuple) and v and v[0] in ('t', 'phi')
def temps(v):
    """Temporaries a value needs, outermost first."""
    if isinstance(v, tuple) and v:
        if v[0] in ('t', 'phi'): yield v; return
        for w in v:
            if isinstance(w, tuple): yield from temps(w)
def reads(v):
    return any(w[0] in ('ref', 'el', 'argi') for w in walk(v) if w)

class Asm:
    def __init__(s, f):
        s.f = f; s.nm = {}; s.localargs = 0; s.label = {}; s.out = []; s.used_locals = {}
        s.graph(); s.mark(); s.emit()
    # --- simplify the block graph
    def graph(s):
        f = s.f; B = s.B = {k: [list(r), list(suc)] for k, (r, suc) in f.blocks.items()}
        for r, _ in B.values():
            for n in r:
                if n[1] == 'localargs': s.localargs = n[2][0]
        s.entry = (f.a, ())
        s.phi_at = defaultdict(set)
        for v in s.allphis(): s.phi_at[v[1]].add(v[2])
        s.usedphi = set()
    def allphis(s):
        for r, suc in s.B.values():
            for n in r: yield from (w for w in walk(n[2]) if w and w[0] == 'phi')
    def copies(s, k, st):
        """Merged values that must be written on the edge into block k: [(phi, source value)]."""
        out = []
        for key in s.phi_at.get(k[0], ()):
            p = ('phi', k[0], key)
            if p in s.usedphi and s.f.at_key(s.f.seen[k], key) == p:
                v = s.f.at_key(st, key)
                if v != p: out.append((p, v))
        return sorted(out, key=str)
    def mark(s):
        """Which results and merged values are needed."""
        s.defs = defaultdict(list); s.need = set(); s.uses = Counter(); work = []; live = set()
        for k, (r, suc) in s.B.items():
            for i, n in enumerate(r): s.defs[('t', n[0])].append((k, i))
        def want(v, w=1):
            for t in temps(v):
                if t not in s.need: s.need.add(t); work.append(t)
        def effect(n): return s.klass(n) == 2
        for k, (r, suc) in s.B.items():
            for n in r:
                if n[1] in ('set', 'inplace', 'with', 'ret', 'if', 'script') or effect(n): want(n[2])
        done = set()
        while work:
            t = work.pop()
            if t[0] == 't':
                for k, i in s.defs[t]: want(s.B[k][0][i][2])
            else:
                s.usedphi.add(t); s.phi_at[t[1]].add(t[2])
                for k, (r, suc) in s.B.items() if False else [(k, s.B[k]) for k in s.preds(t[1])]:
                    for d, st in suc:
                        if d[0] == t[1]:
                            if s.f.at_key(s.f.seen[d], t[2]) == t: want(s.f.at_key(st, t[2]))
    def preds(s, ad):
        if not hasattr(s, 'P'):
            s.P = defaultdict(list)
            for k, (r, suc) in s.B.items():
                for d in {d[0] for d, _ in suc}: s.P[d].append(k)
        return s.P[ad]
    def klass(s, n):
        """0 depends on nothing that changes, 1 reads game state, 2 changes it."""
        k = n[1]
        if k in ('script', 'set', 'inplace', 'with', 'endwith', 'ret', 'toarray', 'method', 'localargs', 'if'): return 2
        if k == 'call' and n[2][0] not in PURE: return 2
        return 1 if k in ('read', 'call') or reads(n[2]) else 0
    # --- output helpers
    def o(s, x): s.out.append(x)
    def local(s, v):
        if v not in s.nm: s.nm[v] = '%s%d' % ('_t' if v[0] == 't' else '_p' if v[0] == 'phi' else '_a' if v[0] == 'a' else '_' + v[0] + '_', v[1] if v[0] == 'a' else sum(1 for q in s.nm if q[0] == v[0]))
        return s.nm[v]
    def L(s, k):
        if k not in s.label: s.label[k] = len(s.label)
        return '[L%d]' % s.label[k]
    def conv(s, a, b):
        if a != b: s.o('conv.%s.%s' % (a, b))
    def V(s, v): s.conv(s.E(v), 'v')
    def I(s, v):
        """Array index: pushed as an integer."""
        if isint(v) or isinstance(v, tuple) and v[0] == 'fc' and flt(v[1]) == int(flt(v[1])):
            s.o('pushi.e %d' % (v if isint(v) else int(flt(v[1])))); return
        s.V(v); s.o('conv.v.i')
    def E(s, v):
        """Push a value; returns its stack type."""
        if v is None: raise Bad('no value')
        if isinstance(v, bool): v = int(v)
        if isint(v) and 0x101958000 <= v < 0x101e40000: return s.E(s.f.val(None, v))  # the address of a constant
        if isint(v):
            v = s32(v)
            if -32768 <= v < 32768: s.o('pushi.e %d' % v); return 'i'
            if -1 << 31 <= v < 1 << 31: s.o('push.i %d' % v); return 'i'
            s.o('push.l %d' % v); return 'l'
        k = v[0]
        if k == 'fc':
            x = flt(v[1])
            if x == int(x) if abs(x) < 1 << 31 else False: return s.E(int(x))
            s.o('push.d %s' % repr(x).upper()); return 'd'
        if k in ('str', 'cstr', 'strp'): s.o('push.s "%s"' % v[1].replace('\\', '\\\\').replace('"', '\\"').replace('\n', '\\n').replace('\r', '\\r')); return 's'
        if k == 'undef': s.o('pushbltn.v builtin.undefined'); return 'v'
        if k == 'bool': 
            if isinstance(v[1], bool): return s.E(int(v[1]))
            return s.E(v[1])
        if k in ('t', 'phi'):
            if k == 't' and v in s.pend:
                n = s.pend.pop(v)[0]; return s.N(n)
            s.o('pushloc.v local.' + s.local(v)); return 'v'
        if k == 'arg':
            if v[1] < s.localargs: s.o('pushloc.v local.' + s.local(('a', v[1])))
            elif v[1] < 16: s.o('push.v arg.argument%d' % v[1])
            else: s.o('pushi.e -15'); s.o('pushi.e %d' % v[1]); s.o('push.v [array]self.argument')
            return 'v'
        if k == 'argi': s.o('pushi.e -15'); s.I(v[1]); s.o('push.v [array]self.argument'); return 'v'
        if k == 'argc': s.o('pushbltn.v builtin.argument_count'); return 'v'
        if k == 'arr': return s.E(v[1])
        if k == 'ref': s.ref(v, 'push'); return 'v'
        if k == 'el': s.elem(v, None); return 'v'
        if k == 'field' and v[2] == 0: return s.E(v[1])
        if k == 'func' or k == 'script': s.o('push.i [function]' + v[1]); return 'i'
        if k == 'sh': s.V(v[1]); s.o('pushi.e %d' % (1 << v[2])); s.o('mul.i.v'); return 'v'
        if k == 'bin': return s.bin(v)
        if k in ('self', 'other'): s.o('call.i @@%s@@(argc=0)' % ('This' if s.level(v) == 'self' else 'Other')); return 'v'
        raise Bad('value %s' % str(v)[:60])
    def bin(s, v):
        op = v[1]; a = v[2:]
        if op in CONVS: return s.E(a[0])
        if op == 'and' and a[1] == 1 and isinstance(a[0], tuple): return s.E(a[0]) if False else s.arith('and', a[0], 1)
        if op == 'fneg' or op == 'neg': s.V(a[0]); s.o('neg.v'); return 'v'
        if op == 'fabs': s.V(a[0]); s.o('call.i abs(argc=1)'); return 'v'
        if op == 'fsqrt': s.V(a[0]); s.o('call.i sqrt(argc=1)'); return 'v'
        if op == 'cset': s.cond(('b.' + a[0], a[1], None)); return 'b'
        if op in ('fcsel', 'csel'):
            n = len(s.label); e = s.L(('sel', n)); d = s.L(('sel', n, 1)); p = s.cond(('b.' + a[2], a[3], None)); s.o('bf ' + e); s.V(a[0]); s.o('b ' + d); s.o(':' + e); s.V(a[1]); s.o(':' + d); return 'v'
        if op in ('madd', 'fmadd'): s.V(a[2]); s.arith('*', a[0], a[1]); s.o('add.v.v'); return 'v'
        if op == 'msub':
            s.V(a[2]); s.arith('*', a[0], a[1]); s.o('sub.v.v'); return 'v'
        if op in ('fnmul',): s.arith('*', a[0], a[1]); s.o('neg.v'); return 'v'
        if op == 'frintm': s.V(a[0]); s.o('call.i floor(argc=1)'); return 'v'
        if op == '+' and isinstance(a[0], tuple) and a[0][:2] == ('bin', 'asr') and a[0][2][:2] == ('bin', 'smulh'):  # division by a constant
            return s.arith('div', a[0][2][2], round((1 << 64 + a[0][3]) / a[0][2][3]))
        if op in BINS: return s.arith(BINS[op], a[0], a[1])
        raise Bad('arithmetic ' + op)
    def arith(s, op, a, b):
        s.V(a)
        if isint(b) or isinstance(b, tuple) and b[0] in ('fc', 'str', 'cstr', 'strp'): t = s.E(b)
        else: s.V(b); t = 'v'
        s.o('%s.%s.v' % (OPS[op], t)); return 'v'
    def compare(s, op, a, b):
        s.V(a)
        if isint(b) or isinstance(b, tuple) and b[0] in ('fc', 'str', 'cstr', 'strp'): t = s.E(b)
        else: s.V(b); t = 'v'
        s.o('cmp.%s.v %s' % (t, CMP[op]))
    def level(s, i):
        c = s.ctx
        if i == c[-1][0]: return 'self'
        if len(c) > 1:
            if i == c[-1][1] or i == c[-2][0]: return 'other'
        elif i == c[-1][1]: return 'other'
        raise Bad('instance %s from inside another with' % str(i))
    def owner(s, i):
        """'self', 'other', 'global', an object index, or a value to push."""
        if i[0] in ('self', 'other'): return s.level(i)
        if i[0] == 'global': return 'global'
        if i[0] == 'inst': i = i[1]
        if i[0] == 'static': return 'global'  # only the helper functions of struct literals live there
        v = i[1]
        if isinstance(v, tuple) and v[0] == 'fc': v = int(flt(v[1]))
        if isint(v):
            v = s32(v)
            if v in (-1, -2, -5): return {-1: 'self', -2: 'other', -5: 'global'}[v]
        return v
    def ref(s, r, how, t='v'):
        w = s.owner(r[1]); n = r[2]
        if r[3] == 'B' and how == 'push': s.o('pushbltn.v builtin.' + n); return
        p = 'push.v ' if how == 'push' else 'pop.v.%s ' % t
        if r[3] == 'B': s.o(p + 'builtin.' + n)
        elif w == 'global': s.o(('pushglb.v ' if how == 'push' else p) + 'global.' + n)
        elif w in ('self', 'other'): s.o(p + w + '.' + n)
        elif isint(w) and 0 <= w < 32768: s.o(p + '%d.%s' % (w, n))
        else: s.V(w); s.o('pushi.e -9'); s.o(p + '[stacktop]self.' + n)
    def scope(s, r):
        w = s.owner(r[1]); c = {'self': -1, 'other': -2, 'global': -5}.get(w if isinstance(w, str) else None, w)
        if r[3] == 'B': c = -1
        if isint(c) and -32768 < c < 32768: s.o('pushi.e %d' % c)
        else: s.V(c); s.o('pushi.e -9')
    def elem(s, v, store):
        """Read an element, or store the value already on the stack into it."""
        idx = []
        while v[0] == 'el': idx.append(v[2]); v = v[1]
        idx.reverse()
        while v[0] == 'field' and v[2] == 0: v = v[1]
        if v[0] == 'ref':
            s.scope(v); s.I(idx[0])
            if len(idx) == 1: s.o(('pop.v.v' if store else 'push.v') + ' [array]self.' + v[2]); return
            s.o('push.v [%s]self.%s' % ('arraypopaf' if store else 'arraypushaf', v[2])); idx = idx[1:]
        else: s.V(v)
        for i in idx[:-1]: s.I(i); s.o('pushac.e')
        s.I(idx[-1]); s.o('popaf.e' if store else 'pushaf.e')
    def assign(s, lv, push):
        if lv[0] == 'ref':
            t = push(); s.ref(lv, 'pop', t if t in 'visd' else (s.conv(t, 'v'), 'v')[1])
        elif lv[0] == 'el': s.conv(push(), 'v'); s.elem(lv, True)
        elif lv[0] == 'arg':
            if lv[1] >= s.localargs: raise Bad('assignment to an argument')
            s.conv(push(), 'v'); s.o('pop.v.v local.' + s.local(('a', lv[1])))
        else: raise Bad('assignment to %s' % str(lv)[:50])
    # --- nodes
    def N(s, n):
        """Emit a node whose result ends up on the stack; returns its type."""
        ad, k, a, ctx = n
        if k == 'read': return s.E(a[0])
        if k == 'op': return s.arith(*a)
        if k == 'neg': s.V(a[0]); s.o('neg.v'); return 'v'
        if k == 'cmp': s.compare(*a); return 'b'
        if k in ('call', 'script'):
            for v in reversed(a[1:]): s.V(v)
            s.o('call.i %s(argc=%d)' % (SPECIAL.get(a[0], a[0]), len(a) - 1)); return 'v'
        if k == 'toarray':
            v = a[0]
            if isinstance(v, tuple) and v[0] in ('undef', 'fc', 'str', 'lost') or isint(v): s.o('call.i @@NewGMLArray@@(argc=0)'); return 'v'
            return s.E(v)
        if k == 'method':
            fn = a[0]
            if not isint(fn): raise Bad('method value')
            fn = sym(fn)[1]; fn = re.match(r'__Z(\d+)(.*)', fn); s.o('push.i [function]' + fn[2][:int(fn[1])]); s.o('conv.i.v'); s.o('pushi.e -1'); s.o('conv.i.v'); s.o('call.i method(argc=2)'); return 'v'
        raise Bad('node ' + k)
    def order(s, v):
        """Pending results used by v, in the order they will be pushed."""
        out = []
        def go(v):
            if isinstance(v, tuple) and v:
                if v[0] == 't':
                    if v in s.pend: go2(s.pend[v][0]); out.append(v)
                    return
                if v[0] == 'phi': return
                for w in v:
                    if isinstance(w, tuple): go(w)
        def go2(n): go(n[2][::-1] if n[1] in ('call', 'script') else n[2])
        go(v); return out
    def clash(s, a, b): return a + b > 2  # a change against a read or another change
    def flush(s, t):
        if t not in s.pend: return
        n, c, i = s.pend[t]
        for u in [u for u, (_, cu, iu) in s.pend.items() if iu < i and s.clash(cu, c)]: s.flush(u)
        if t not in s.pend: return
        s.order_ok(n, c, i)
        if t not in s.pend: return
        del s.pend[t]; sv, s.ctx = s.ctx, n[3]; s.conv(s.N(n), 'v'); s.o('pop.v.v local.' + s.local(t)); s.ctx = sv
    def order_ok(s, n, c, idx=1 << 60):
        """Before emitting n: write out pending results that may not move past it or past each other."""
        args = n[2][::-1] if n[1] in ('call', 'script') else (n[2][1], n[2][0]) if n[1] == 'set' else n[2]
        while True:
            q = s.order(args); bad = None
            for i, x in enumerate(q):
                for y in q[i + 1:]:
                    if s.pend[y][2] < s.pend[x][2] and s.clash(s.pend[x][1], s.pend[y][1]): bad = y
                if c == 2 and n[1] in ('set', 'inplace') and False: pass
            # values read directly by n while pending results that change things run first is what the original did
            if bad is None:
                rest = [t for t in s.pend if t not in q and t != ('t', n[0]) and s.pend[t][2] < idx]
                m = max([c] + [s.pend[x][1] for x in q])
                for t in rest:
                    if s.clash(s.pend[t][1], m): bad = t; break
            # direct reads in n happen after its operands were computed; a pending change used by n must not follow such a read on the stack
            if bad is None and reads(args) and len(args) > 1:
                for x in q:
                    if s.pend[x][1] == 2: bad = x; break
            if bad is None: return
            s.flush(bad)
    def signs(s, c):
        """If c only depends on one comparison result, the operator it stands for."""
        ts = {t for t in walk(c) if t and t[0] == 't' and s.kind(t) == 'compare'}
        if len(ts) != 1: return None
        t = ts.pop(); S_ = set()
        for r in (-1, 0, 1):
            v = ev(c if not isinstance(c, tuple) or c[0] != 'taken' else c, {t: r})
            if v is None: return None
            S_.add((r, v))
        return t, S_
    def kind(s, t):
        d = s.defs.get(t); return s.B[d[0][0]][0][d[0][1]][1] if d else None
    def cond(s, a):
        """Push the truth of 'the branch is taken'."""
        m, c, bit = a; k = m[2:] if m[1] == '.' else None
        ts = {t for t in walk(c) if t and t[0] == 't' and s.kind(t) == 'compare'} if isinstance(c, tuple) else set()
        if len(ts) == 1:
            t = ts.pop(); S_ = set()
            for r in (-1, 0, 1, -2):  # -2: the two cannot be compared
                v = ev(c, {t: r if r >= 0 else (1 << 32) + r})
                if v is None: raise Bad('condition %s' % str(c)[:70])
                if cc(k, v) if k else (v == 0) == (m == 'cbz') if m[:2] == 'cb' else (v >> bit & 1 == 0) == (m == 'tbz'): S_.add(r)
            odd = -2 in S_; S_.discard(-2); inv = False
            if S_ and len(S_) < 3 and odd != (S_ == {-1, 1}): S_ = {-1, 0, 1} - S_; inv = True
            if not S_ or len(S_) == 3: s.o('push.e %d' % (1 if S_ else 0)) if False else (s.o('pushi.e %d' % (1 if S_ else 0)), s.o('conv.i.b')); return
            op = next(o for o, w in SIGNS.items() if w == S_)
            if t in s.pend: n = s.pend.pop(t)[0]; s.compare(op, *n[2])
            else: s.compare(op, ('cmpa', t), ('cmpb', t)) if False else s.cmp_saved(op, t)
            if inv: s.o('not.b')
            return
        if k:
            if c[0] in ('cmp', 'fcmp'): s.compare(CCOP[k], c[1], ('fc', EPSB) if c[2] == ('eps',) else c[2]); return
            if c[0] == 'cmn' and isint(c[2]): s.compare(CCOP[k], c[1], -s32(c[2])); return
            if c[0] == 'tst' and k in ('eq', 'ne'): s.arith('and', c[1], c[2]); s.o('pushi.e 0'); s.o('cmp.i.v ' + ('EQ' if k == 'eq' else 'NEQ')); return
            raise Bad('condition %s %s' % (m, str(c)[:60]))
        s.B_(c)
        if m in ('cbz', 'tbz'): s.o('not.b')
    def B_(s, c):
        if isinstance(c, tuple) and c[0] == 'bin' and c[1] in ('and', 'orr', 'eor') and not (isint(c[3]) and c[3] not in (0, 1)):
            s.B_(c[2]); s.B_(c[3]); s.o({'and': 'and', 'orr': 'or', 'eor': 'xor'}[c[1]] + '.b.b'); return
        s.conv(s.E(c), 'b')
    def cmp_saved(s, op, t):
        s.o('pushloc.v local.' + s.local(('ca', t))); s.o('pushloc.v local.' + s.local(('cb', t))); s.o('cmp.v.v ' + CMP[op])
    # --- blocks
    def usecount(s):
        """Consumers of each result: (block, node index)."""
        U_ = defaultdict(set)
        for k, (r, suc) in s.G.items():
            for i, n in enumerate(r):
                if n[1] not in ('set', 'inplace', 'with', 'ret', 'if', 'script', 'localargs', 'endwith') and s.klass(n) != 2 and ('t', n[0]) not in s.need: continue
                seen = Counter(temps(n[2]))
                for t, c in seen.items():
                    U_[t].add((k, i))
                    if c > 1 and s.kind(t) != 'compare': U_[t].add((k, i, 'twice'))
            for j, e in enumerate(suc):
                for p, v in e[1]:
                    for t in temps(v): U_[t].add((k, 'edge', j, p))
        return U_
    def emit(s):
        B = s.B; s.G = {k: [r, [[d, s.copies(d, st), s.dummy(d, st), st] for d, st in suc]] for k, (r, suc) in B.items()}; Gr = s.G
        ch = True
        while ch:  # drop empty blocks and branches that lead to the same place either way
            ch = False
            for k, (r, suc) in Gr.items():
                for e in suc:
                    h = 0
                    while h < 500:
                        q, qs = Gr[e[0]]
                        if len(qs) != 1 or qs[0][1] or qs[0][2] or qs[0][0] == e[0] or any(s.alive(n) for n in q): break
                        e[0] = qs[0][0]; h += 1; ch = True
                if len(suc) == 2 and suc[0][0] == suc[1][0] and not any(e[1] or e[2] for e in suc) and r and r[-1][1] == 'if' and not any(q and q[0] in ('count', 'next') for q in walk(r[-1][2])):
                    Gr[k] = [r[:-1], suc[:1]]; ch = True
        reach = {s.entry}; w = [s.entry]
        while w:
            for e in Gr[w.pop()][1]:
                if e[0] not in reach: reach.add(e[0]); w.append(e[0])
        s.G = Gr = {k: v for k, v in Gr.items() if k in reach}
        s.U = s.usecount(); s.pend = {}; s.count = 0; s.ctx = CTX0
        # merge straight lines
        pre = Counter(e[0] for k, (r, suc) in Gr.items() for e in suc); pre[s.entry] += 1; order = sorted(Gr, key=lambda k: (k[0], str(k[1])))
        nxt = {}
        for k in order:
            if len(Gr[k][1]) == 1 and pre[Gr[k][1][0][0]] == 1: nxt[k] = Gr[k][1][0][0]
        s.chain = {}
        inner = set(nxt.values()); chains = [k for k in order if k not in inner]
        if s.entry in chains: chains.remove(s.entry)
        chains = [s.entry] + chains
        for k in chains:
            c = k
            while True:
                s.chain[c] = k
                if c not in nxt: break
                c = nxt[c]
        def res(k): return k
        s.res = res
        if s.localargs:
            for i in range(s.localargs): s.o('push.v arg.argument%d' % i); s.o('pop.v.v local.' + s.local(('a', i)))
        tail = []
        for q, k in enumerate(chains):
            after = chains[q + 1] if q + 1 < len(chains) else None
            s.o(':' + s.L(k)); c = k
            while True:
                term = s.body(c, c in nxt)
                if c in nxt:
                    s.edge(c, 0); c = nxt[c]; continue
                break
            s.finish(c, term, after, tail)
            for t in tail: t()
            tail.clear()
        s.peephole()
    def alive(s, n):
        return n[1] in ('set', 'inplace', 'with', 'ret', 'script', 'method') or n[1] == 'endwith' and n[2][0] != 0 or n[1] == 'if' or s.klass(n) == 2 and n[1] not in ('localargs', 'endwith') or ('t', n[0]) in s.need
    def dummy(s, d, st):
        """Is this an edge where a finished `with` meets a path that is still inside it?"""
        return sum(isinstance(q, tuple) and q[0] == 'live' and v[1] != 0 and st[1].get(q, (0, 0))[1] == 0 for q, v in s.f.seen[d][1].items())
    def body(s, k, more):
        r = s.G[k][0]; term = None
        for i, n in enumerate(r):
            ad, kd, a, ctx = n; s.ctx = ctx; t = ('t', ad); s.count += 1
            if kd == 'localargs': continue
            if kd in ('if', 'with'): term = n if kd == 'if' else term; s.withn = n if kd == 'with' else getattr(s, 'withn', None)
            if kd == 'if': continue
            c = s.klass(n)
            if c < 2 and t not in s.need: continue
            for u in [u for u in s.pend if u == t or t in set(temps(s.pend[u][0][2]))]: s.flush(u)
            c0 = s.chain[k]; same = lambda u: len(u) == 1 and s.chain[next(iter(u))[0]] == c0 and len(s.defs[t]) == 1 and t not in set(temps(a))
            if kd == 'compare':
                u = {x[:2] for x in s.U[t]}
                if same(u): s.pend[t] = (n, c, s.count); continue
                s.order_ok(n, c)
                for w, v in (('ca', a[0]), ('cb', a[1])): s.V(v); s.o('pop.v.v local.' + s.local((w, t)))
                continue
            if kd in ('read', 'op', 'neg', 'cmp', 'call', 'script', 'toarray', 'method'):
                u = s.U.get(t, ())
                if not u:
                    s.order_ok(n, c); s.conv(s.N(n), 'v'); s.o('popz.v'); continue
                if same(u) and kd != 'toarray': s.pend[t] = (n, c, s.count); continue
                s.order_ok(n, c); s.conv(s.N(n), 'v'); s.o('pop.v.v local.' + s.local(t)); continue
            s.order_ok(n, c)
            if kd == 'set': s.assign(a[0], lambda: s.E(a[1]))
            elif kd == 'inplace': s.assign(a[1], lambda: s.arith(a[0], a[1], a[2]))
            elif kd == 'with':
                v = a[0]
                if isinstance(v, tuple) and v[0] == 'fc' and flt(v[1]) == int(flt(v[1])) or isint(v): s.E(v)
                else: s.V(v); s.o('pushi.e -9')
                s.mid = len(s.label); s.o('pushenv ' + s.L(('empty', ad)))
            elif kd == 'endwith':
                if a[0] != 0: s.o('popenv <drop>')
            elif kd == 'ret':
                if a[0] == ('undef',): s.o('exit.i')
                else: s.V(a[0]); s.o('ret.v')
            else: raise Bad('node ' + kd)
        return term
    def edge(s, k, j):
        """Values that merge at the target, then any `with` bookkeeping."""
        _, cp, dm, st = s.G[k][1][j]; s.ctx = s.f.levels(st); s.count += 1
        if cp:
            fake = (0, 'edge', tuple(v for _, v in cp), s.ctx); s.order_ok(fake, 1 if any(reads(v) for _, v in cp) else 0)
            for p, v in cp:
                if isinstance(v, tuple) and v[0] == 'lost': s.lost = getattr(s, 'lost', 0) + 1; v = ('undef',)
                s.V(v)
            for p, v in reversed(cp): s.o('pop.v.v local.' + s.local(p))
        for _ in range(dm):
            e = s.L(('dummy', len(s.label))); s.o('pushi.e -1'); s.o('pushenv ' + e); s.o(':' + e)
    def finish(s, k, term, after, tail):
        suc = s.G[k][1]
        def go(j):
            s.edge(k, j); d = s.res(suc[j][0])
            if s.pend: [s.flush(t) for t in list(s.pend)]
            return d
        if not suc: s.pend.clear() if not any(c == 2 for _, c, _ in s.pend.values()) else [s.flush(t) for t in list(s.pend)]; return
        if len(suc) == 1:
            d = go(0)
            if d != after: s.o('b ' + s.L(d))
            return
        ad, _, a, ctx = term; s.ctx = ctx; w = [q for q in walk(a[1]) if q and q[0] in ('count', 'next')] if isinstance(a[1], tuple) else []
        s.count += 1
        if w:
            q = w[0]; [s.flush(t) for t in list(s.pend)]
            e = next(j for j in (0, 1) if suc[j][3][1].get(('live', q[2]), (0, 0))[1] == 0); b = 1 - e
            if q[0] == 'count':
                d = go(b); s.o('b ' + s.L(d)); s.o(':' + s.L(('empty', q[1]))); s.o('popenv ' + s.L(('empty', q[1])))
                d = go(e); 
                if d != after: s.o('b ' + s.L(d))
            else:
                if suc[b][1] or suc[b][2]: t = ('back', k); s.o('popenv ' + s.L(t))
                else: t = None; s.o('popenv ' + s.L(s.res(suc[b][0])))
                d = go(e); s.o('b ' + s.L(d))
                if t: s.o(':' + s.L(t)); d = go(b); s.o('b ' + s.L(d))
            return
        d0, d1 = s.res(suc[0][0]), s.res(suc[1][0]); x0 = suc[0][1] or suc[0][2]; x1 = suc[1][1] or suc[1][2]
        fake = (0, 'cond', (a[1],), ctx)
        # results also needed on the edges must be saved before the branch
        on_edge = {t for j in (0, 1) for _, v in suc[j][1] for t in temps(v)}
        for t in list(s.pend):
            if t in on_edge or t not in set(temps(a[1])) and t in s.pend and not any(t in set(temps(s.pend[u][0][2])) for u in s.pend): s.flush(t)
        if d0 == d1 and not x0 and not x1 and not set(temps(a[1])) & set(s.pend):
            if d0 != after: s.o('b ' + s.L(d0))
            return
        s.order_ok(fake, 1); s.cond(a)
        if not x0 and d0 == after and not x1: s.o('bf ' + s.L(d1)); return
        if x0:
            t = ('edge', k); s.o('bt ' + s.L(t))
            def later(): s.o(':' + s.L(t)); d = go(0); s.o('b ' + s.L(d))
            tail.append(later)
        else: s.o('bt ' + s.L(d0))
        d = go(1)
        if d != after or x0: s.o('b ' + s.L(d))
    def peephole(s):
        out = []
        for x in s.out:
            if x[:2] in ('bt', 'bf') and out and out[-1] == 'not.b': out.pop(); x = ('bf' if x[:2] == 'bt' else 'bt') + x[2:]
            if x == 'conv.v.b' and out and out[-1] == 'conv.b.v': out.pop(); continue
            if x.startswith(('b ', 'exit', 'popz')) and out and (out[-1].startswith('b ') or out[-1] in ('exit.i', 'ret.v')): continue
            if x[0] == ':' and out and out[-1] == 'b ' + x[1:]: out.pop()
            if x.startswith('pushloc.v') and out and out[-1] == 'pop.v.v' + x[9:] and False: pass
            out.append(x)
        s.out = out
        # number the labels that are used
        used = {m for x in out if x[0] != ':' for m in re.findall(r' (\[L\d+\])$', x)}; seq = {}; res = []
        for x in out:
            if x[0] == ':':
                if x[1:] in used: seq[x[1:]] = len(seq) + 1; res.append(x)
            else: res.append(x)
        s.lines = [':[%d]' % seq[x[1:]] if x[0] == ':' else re.sub(r' (\[L\d+\])$', lambda m: ' [%d]' % seq[m[1]], x) for x in res]
        s.locals = [s.nm[k] for k in s.nm]
EPSB = d2b(1e-5)
def name_of(n):
    m = re.match(r'__Z(\d+)(.*)', n); return m[2][:int(m[1])] if m else n.lstrip('_')
def slots(L):
    """Share local variables between values that are never needed at the same time; drop store/load pairs."""
    def once(L):
        at = {x[1:]: i for i, x in enumerate(L) if x[0] == ':'}; ids = {}; n = len(L); use = [None] * n; de = [None] * n
        for i, x in enumerate(L):
            m = re.match(r'(pushloc\.v|pop\.v\.v) local\.(\w+)$', x)
            if m: (use if m[1] == 'pushloc.v' else de)[i] = ids.setdefault(m[2], len(ids))
            else: assert ' local.' not in x or x.startswith('push.s'), x
        st = sorted({0, *at.values(), *(i + 1 for i, x in enumerate(L) if re.match(r'(b|bt|bf|pushenv|popenv) |exit|ret', x) and i + 1 < n)}); en = st[1:] + [n]; no = {a: k for k, a in enumerate(st)}
        suc = []
        for a, b in zip(st, en):
            x = L[b - 1]; q = []; m = re.search(r' (\[\d+\])$', x)
            if m and re.match(r'(b|bt|bf|pushenv|popenv) ', x): q.append(no[at[m[1]]])
            if not x.startswith(('b ', 'exit', 'ret')) and b < n: q.append(no[b])
            suc.append(q)
        live = [0] * len(st); pre = [[] for _ in st]
        for k, q in enumerate(suc):
            for j in q: pre[j].append(k)
        def back(k, f=None):
            v = 0
            for j in suc[k]: v |= live[j]
            for i in range(en[k] - 1, st[k] - 1, -1):
                if f and de[i] is not None: f(i, v)
                if de[i] is not None: v &= ~(1 << de[i])
                if use[i] is not None: v |= 1 << use[i]
            return v
        W = set(range(len(st)))
        while W:
            k = max(W); W.discard(k); v = back(k)
            if v != live[k]: live[k] = v; W.update(pre[k])
        return ids, de, use, back, live, len(st)
    for _ in range(6):
        ids, de, use, back, live, nb = once(L); kill = {}
        def f(i, v):
            d = de[i]
            if not v >> d & 1: kill[i] = 'popz.v'
            elif i + 1 < len(L) and use[i + 1] == d: pair.append(i)
        pair = []
        for k in range(nb): back(k, f)
        cnt = Counter(u for u in use if u is not None)
        for i in pair:
            if cnt[de[i]] == 1: kill[i] = kill[i + 1] = None
        if not kill: break
        L = [kill.get(i, x) for i, x in enumerate(L)]; L = [x for x in L if x is not None]
    names = list(ids); inter = [0] * len(names)
    def h(i, v):
        d = de[i]; v &= ~(1 << d); inter[d] |= v
        while v: b = v & -v; inter[b.bit_length() - 1] |= 1 << d; v ^= b
    for k in range(nb): back(k, h)
    start = live[0] if nb else 0; col = {}; cls = []  # variables read before any store keep their own slot
    for d in range(len(names)):
        c = 0
        if not start >> d & 1:
            while c < len(cls) and (cls[c] & inter[d] or cls[c] & start): c += 1
        else: c = len(cls)
        if c == len(cls): cls.append(0)
        cls[c] |= 1 << d; col[names[d]] = '_v%d' % c
    return [re.sub(r'^(pushloc\.v|pop\.v\.v) local\.(\w+)$', lambda m: m[1] + ' local.' + col[m[2]], x) for x in L], ['_v%d' % c for c in range(len(cls))]
def tidy(L):
    """Drop copies of a variable to itself, and the empty blocks and jumps that they leave behind."""
    J = re.compile(r'(b|bt|bf) (\[\d+\])$')
    while True:
        M = []; i = 0; n = len(L)
        while i < n:
            if i + 1 < n and L[i].startswith('pushloc.v ') and L[i + 1] == 'pop.v.v ' + L[i][10:]: i += 2; continue
            M.append(L[i]); i += 1
        at = {x[1:]: i for i, x in enumerate(M) if x[0] == ':'}
        def where(t):  # the label that a jump to t ends up at
            seen = set()
            while t not in seen:
                seen.add(t); i = at[t]
                while i < len(M) and M[i][0] == ':': i += 1
                if i < len(M) and M[i].startswith('b '): t = M[i][2:]
                else: return t
            return t
        R = []; dead = False
        for x in M:
            if x[0] == ':': dead = False
            if dead: continue
            m = J.match(x)
            if m: x = m[1] + ' ' + where(m[2])
            R.append(x); dead = x.startswith('b ') or re.match(r'(exit|ret)\b', x) is not None
        used = {m[1] for x in R if x[0] != ':' for m in [re.match(r'(?:b|bt|bf|pushenv|popenv) (\[\d+\])$', x)] if m}
        R = [x for x in R if x[0] != ':' or x[1:] in used]; Q = []; i = 0
        while i < len(R):
            m = J.match(R[i]); j = i + 1; k = i + 2
            while m and j < len(R) and R[j][0] == ':':
                if R[j][1:] == m[2]: break
                j += 1
            if m and m[1] == 'b' and j < len(R) and R[j] == ':' + m[2]: i += 1; continue
            if m and m[1] != 'b' and i + 1 < len(R) and R[i + 1].startswith('b '):  # "if a goto X; goto Y; X:" -> "unless a goto Y"
                while k < len(R) and R[k][0] == ':' and R[k][1:] != m[2]: k += 1
                if k < len(R) and R[k] == ':' + m[2]: Q.append(('bf ' if m[1] == 'bt' else 'bt ') + R[i + 1][2:]); i += 2; continue
            Q.append(R[i]); i += 1
        if Q == L: return L
        L = Q
def build(g):
    f = Fn(*g); a = Asm(f); a.lines, a.locals = slots(a.lines); a.lines = tidy(a.lines); return name_of(g[1]), a.lines, a.locals, getattr(a, 'lost', 0)
def job(g):
    try: return build(g)
    except Bad as e: return name_of(g[1]), 'BAD ' + str(e), None, 0
    except Exception as e:
        import traceback; tb = traceback.extract_tb(e.__traceback__)[-1]; return name_of(g[1]), 'CRASH %s %s:%d' % (repr(e)[:80], tb.name, tb.lineno), None, 0
def translate():
    """Translate every function -> asm12.pkl, always in the same order (the script order of the data file follows it)."""
    from multiprocessing import Pool
    t = time.time()
    with Pool(min(6, os.cpu_count() or 1)) as p: r = list(p.imap(job, sorted(G, key=lambda g: g[0] - end(g[0])), 1))
    ok = [x for x in r if isinstance(x[1], list)]
    pickle.dump({x[0]: x[1:] for x in r}, open(os.path.join(YYC, 'asm12.pkl'), 'wb'))
    print(len(ok), '/', len(r), 'written;', sum(len(x[1]) for x in ok), 'instructions;', sum(len(x[2]) for x in ok), 'locals;', sum(x[3] > 0 for x in ok), 'with undefined merges; %.0fs' % (time.time() - t), flush=True)
    C = Counter(); ex = {}
    for x in r:
        if isinstance(x[1], str): k = re.sub(r'\d{3,}', 'N', x[1])[:110]; C[k] += 1; ex[k] = x[0]
    for k, v in C.most_common(30): print(v, k, '|', ex[k])
    return len(r) - len(ok)
if __name__ == '__main__':
    if len(sys.argv) > 1:
        for g in G:
            if any(w == name_of(g[1]) for w in sys.argv[1:]): r = job(g); print('##', r[0], r[2], 'lost', r[3]); print('\n'.join(r[1]) if isinstance(r[1], list) else r[1])
        sys.exit()
    translate()
