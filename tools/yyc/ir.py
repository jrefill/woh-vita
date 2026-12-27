"""Compiled GML (ARM64, 1.2) -> blocks of GameMaker-level nodes, ready for asm.py.

Values: int, ('fc', bits) number constant, ('str', s), ('undef',), ('bool', v), ('t', ad) result of the node at ad,
('phi', block, key) merged value, ('arg', i), ('argc',), ('ref', inst, name, mode) variable, ('el', base, index) array element,
('bin', op, ...) arithmetic. Pointers to values read as the value they point to.
"""
import struct, re, os, pickle, time, heapq
LIMIT = 600  # seconds for one function; only there to stop an endless pass, a slow PC must stay well below it
from collections import Counter, defaultdict
import lift
from lift import *
HERE = os.path.dirname(os.path.abspath(__file__)); YYC = os.environ.get('WOH_YYC') or os.path.join(HERE, '../../build/yyc'); CACHE = os.path.join(YYC, 'strings.pkl')
def const_strings():
    if os.path.exists(CACHE): return pickle.load(open(CACHE, 'rb'))
    t = {}
    for s in secs:
        if s[0] != '__mod_init_func': continue
        for i in range(s[3] // 8):
            f = Q(s[4] + 8 * i) & 0xffffffff | 0x100000000; r = {}
            for ad, z, m, o in md.disasm_lite(D[off(f):off(end(f))], f):
                q = o.split(', ')
                if m in ('adrp', 'adr'): r[q[0]] = int(q[1][1:], 16)
                elif m == 'add' and q[2][0] == '#': r[q[0]] = r.get(q[1], 0) + int(q[2][1:], 0)
                elif m == 'mov' and q[1] in r: r[q[0]] = r[q[1]]
                elif m in ('bl', 'b') and 'YYConstString' in sym(int(o[1:], 16))[1]: p = off(r['x1']); t[r['x0']] = D[p:D.index(b'\0', p)].decode('utf8', 'surrogateescape')
    os.makedirs(os.path.dirname(CACHE), exist_ok=True); pickle.dump(t, open(CACHE, 'wb')); return t
STR = const_strings()
RES = 1 << 20  # pretend stack offset of the result slot
S0 = {a for a, n in S if n.startswith('_g_VAR')}
CTX0 = ((('self', 0), ('other', 0), None),)
class Split(Exception): pass
class Again(Exception): pass
class Bad(Exception): pass

@lru_cache(None)
def sig(n):
    """signature() with float kinds kept: params string of i, f, d."""
    f, this, sret, ps = signature(n); return f, this, sret, ps
def d2b(x): return struct.unpack('<Q', struct.pack('<d', x))[0]
def f32(b):
    x = struct.unpack('<f', struct.pack('<I', b & 0xffffffff))[0]
    for p in range(1, 10):
        y = float('%.*g' % (p, x))
        if struct.pack('<f', y) == struct.pack('<f', x): return y
    return x
def walk(v):
    if isinstance(v, (tuple, list)):
        yield v
        for w in v:
            if isinstance(w, (tuple, list)): yield from walk(w)
def phis_in(v): return [w for w in walk(v) if isinstance(w, tuple) and w and w[0] == 'phi']
def mkval(kind, v):
    """RValue from its kind and payload."""
    if isinstance(v, tuple) and v[0] == 'phi' or isinstance(kind, tuple): 
        if isinstance(kind, tuple): return None
    if kind == 0:
        if isinstance(v, tuple) and v[0] == 'phi' and isint(v[2]): raise Split((v[1], v[2]))  # raw bits in an integer register
        return ('fc', v) if isint(v) else v
    if kind in (5, 0xffffff): return ('undef',)
    if kind == 1: return ('str', v[1]) if isinstance(v, tuple) and v[0] == 'strp' else None
    if kind in (7, 10): return (v - (1 << 32) if kind == 7 and v >> 31 & 1 else v) if isint(v) else v
    if kind == 13: return ('bool', v == 0x3ff0000000000000 or v == 1) if isint(v) else ('bool', v)
    return None

CC = {'eq': lambda c: c == 0, 'ne': lambda c: c != 0, 'lt': lambda c: c < 0, 'le': lambda c: c <= 0, 'gt': lambda c: c > 0, 'ge': lambda c: c >= 0, 'mi': lambda c: c < 0, 'pl': lambda c: c >= 0, 'ls': lambda c: c <= 0}
def s32(v): return v if v < 0 else v - (1 << 32) if v >> 31 & 1 and v < 1 << 32 else v - (1 << 64) if v >> 63 & 1 else v
def ev(c, sub=None):
    """Evaluate an integer condition value; None when unknown. sub: value -> int."""
    if sub is not None and c in sub: return sub[c]
    if isint(c): return c
    if not isinstance(c, tuple): return None
    if c[0] in ('cmp', 'cmn', 'tst'):
        a, b = ev(c[1], sub), ev(c[2], sub)
        if a is None or b is None: return None
        return ('fl', (s32(a & 0xffffffff if a < 1 << 32 else a) - s32(b & 0xffffffff if b < 1 << 32 else b)) if c[0] == 'cmp' else s32(a & 0xffffffff) + s32(b & 0xffffffff) if c[0] == 'cmn' else a & b, a, b)
    if c[0] == 'ccmp':
        f = ev(c[1], sub)
        if f is None: return None
        if cc(c[5], f): return ev(('cmn' if False else 'cmp', c[2], c[3]), sub)
        n = int(c[4][1:]); return ('nzcv', n)
    if c[0] == 'bin':
        if c[1] == 'cset':
            f = ev(c[3], sub); return None if f is None else int(cc(c[2], f))
        vs = [ev(x, sub) for x in c[2:]]
        if None in vs or not all(map(isint, vs)): return None
        if c[1] == 'and': return vs[0] & vs[1]
        if c[1] == 'orr': return vs[0] | vs[1]
        if c[1] == 'eor': return vs[0] ^ vs[1]
        if c[1] == 'lsl': return vs[0] << (vs[1] & 63)
        if c[1] == 'madd': return vs[0] * vs[1] + vs[2]
        if c[1] == '+': return vs[0] + vs[1]
        if c[1] == '-': return vs[0] - vs[1]
    return None
def cc(k, f):
    if f[0] == 'nzcv':
        N, Z, C, V = f[1] >> 3 & 1, f[1] >> 2 & 1, f[1] >> 1 & 1, f[1] & 1
        return {'eq': Z, 'ne': not Z, 'lt': N != V, 'ge': N == V, 'gt': not Z and N == V, 'le': Z or N != V, 'hi': C and not Z, 'ls': not C or Z, 'hs': C, 'lo': not C, 'mi': N, 'pl': not N}[k]
    if k in ('hi', 'ls', 'hs', 'lo') and len(f) > 2:
        a, b = f[2] & 0xffffffffffffffff, f[3] & 0xffffffffffffffff; return {'hi': a > b, 'ls': a <= b, 'hs': a >= b, 'lo': a < b}[k]
    return CC[k](f[1])

ARITH = {'pl': '+', 'mi': '-', 'ml': '*', 'dv': '/', 'rm': '%'}; INPLACE = {'pL': '+', 'mI': '-', 'mL': '*', 'dV': '/', 'rM': '%'}; CMPS = {'eq': '==', 'ne': '!=', 'lt': '<', 'gt': '>', 'le': '<=', 'ge': '>='}
SAME = {'INT32_RValue', 'REAL_RValue_Ex', 'INT64_RValue', 'BOOL_RValue', 'REAL_RValue', 'YYGetString', 'YYGetInt32', 'YYGetReal', 'YYGetBool'}
SKIP = {'FREE_RValue__Pre', 'PushContextStack', 'PopContextStack', 'YYFree', '___cxa_guard_acquire', '___cxa_guard_release', '___cxa_atexit', 'YYSetInstance'}
OUT = {'Variable_GetValue_Direct': 3, 'Variable_GetBuiltIn_Direct': 3, 'YYGML_Variable_GetValue': 3, 'YYGML_ErrCheck_Variable_GetValue': 3, 'YYGML_array_get': 0, 'YYGML_CallLegacyFunction': 2, 'YYGML_choose': 0, 'YYGML_min': 0, 'YYGML_max': 0, 'YYGML_ds_grid_get': 0}

class Fn(Lift):
    def __init__(s, a, n):
        s.a, s.e, s.n = a, end(a), n; s.I = list(md.disasm_lite(D[off(a):off(s.e)], a)); s.at = {x[0]: i for i, x in enumerate(s.I)}
        s.rvs = {RES}; s.split = defaultdict(set); s.tab = {}; s.inited = set(); s.never = set(); s.soft = set(); s.rec = None; s.arrs = set()
        s.leaders = {a}; s.loops = []
        for ad, z, m, o in s.I:
            if m[:2] in ('b.', 'cb', 'tb') or m == 'b':
                k = re.search(r'#(0x[0-9a-f]+)$', o); t = int(k[1], 16); s.leaders |= {t, ad + 4}
                if a <= t <= ad: s.loops.append((t, ad))
        T0 = time.time()
        for s.tries in range(400):
            s.issues = Counter(); s.grew = False; s.todo = set(); s.bad = None
            try: s.run2()
            except Again: continue
            if time.time() - T0 > LIMIT: raise Bad('took too long, pass %d' % s.tries)
            for b, k in s.todo: s.split[b].add(k)
            if s.bad and not s.todo and not s.grew: raise s.bad
            if not s.grew and not s.todo: break
        else: raise Bad('too many passes')
        s.final()
    def want(s, v):
        """The phis in v cannot be plain values: keep the paths apart instead."""
        p = phis_in(v)
        if p: raise Split((p[0][1][0] if isinstance(p[0][1], tuple) else p[0][1], p[0][2]))
        raise Bad('unusable %s' % (str(v)[:80]))
    # --- values
    def slot(s, M, k):
        if k not in s.rvs: s.rvs.add(k); s.grew = True
        x = M.get(k)
        if x and x[0] == 16: return x[1]
        y = M.get(k + 12)
        if x and x[0] == 8 and isinstance(x[1], tuple) and x[1][0] == 'field' and x[1][2] == 0:
            z = M.get(k + 8)
            if z and z[0] == 8 and z[1] == ('field', x[1][1], 8): return x[1][1]
        if x and y and y[0] == 4:
            v = x[1]
            if x[0] == 4:
                z = M.get(k + 4)
                if not z or not isint(z[1]) or not isint(v): return ('lost', k) if y[1] not in (5, 0xffffff) else ('undef',)
                v |= z[1] << 32
            if isinstance(v, tuple) and v[0] == 'fc': v = v[1]
            r = mkval(y[1], v)
            return r if r is not None else ('lost', k)
        if y and y[0] == 4 and y[1] in (5, 0xffffff): return ('undef',)
        return ('lost', k)
    def val(s, st, p):
        """Value a pointer-to-RValue argument points to."""
        if isinstance(p, tuple):
            if p[0] == 'sp': return s.slot(st[1], p[1])
            if p[0] == 'res': return s.slot(st[1], RES)
            if p[0] == 'field' and p[2] == 0 and isinstance(p[1], tuple) and p[1][0] == 'field' and p[1][2] == 0: return p[1][1]
            if p[0] == 'field' and p[2] == 0: return p[1]
            if p[0] == 'bin' and any(isinstance(w, tuple) and w[0] == 'sp' for w in walk(p)): s.want(p)
            return p
        if p is None: return ('lost', 'arg')
        if p == UNDEF: return ('undef',)
        if p in STR: return ('str', STR[p])
        if p in s.tab or '___swcase' in sym(p)[1]: return s.slot_tab(p)
        o = off(p)
        if o is None and 'constArg' in sym(p)[1]: return ('fc', 0)  # zero-filled memory
        if o is None: raise Bad('value at %x' % p)
        if not p % 8 == 0 or p in S0: raise Bad('no value at %x %s' % (p, sym(p)[1][:50]))
        r = mkval(U(o + 12), Q(o)); 
        if r is None: raise Bad('constant at %x %s' % (p, sym(p)[1][:40]))
        return r
    def slot_tab(s, p):
        x = s.tab.get(p, (4, 0))  # never written: zero
        if x[0] == 16: return x[1]
        k = s.tab.get(p + 12, (4, 0))[1]; v = x[1] | s.tab.get(p + 4, (4, 0))[1] << 32 if x[0] == 4 else x[1]
        r = mkval(k, v)
        if r is None: raise Bad('table entry %s' % str((k, v))[:60])
        return r
    # --- memory
    def store(s, st, p, off_, size, v, ad):
        if isinstance(p, tuple) and p[0] == 'res': p = ('sp', RES)
        if isinstance(p, tuple) and p[0] == 'sp':
            if isinstance(v, tuple) and v[0] == 'fc': v = v[1]
            k = p[1] + off_; M = st[1]
            x = M.get(k & ~0xf if False else k)
            for o in range(k - 15, k + size):
                if o in M and o + M[o][0] > k:
                    z, w = M.pop(o)
                    if z == 16 and size < 16:  # keep the untouched half readable
                        if o == k and size == 8: M[o + 8] = (8, ('field', w, 8))
            if isint(v) and size == 8: M[k] = (4, v & 0xffffffff); M[k + 4] = (4, v >> 32 & 0xffffffff)
            elif isint(v) and size == 16: s.store(st, p, off_, 8, v, ad); s.store(st, p, off_ + 8, 8, v >> 64, ad)
            else: M[k] = (size, v)
        elif isint(p):
            if s.collect is None and '___swcase' in sym(p + off_)[1] and '__ZGV' not in sym(p + off_)[1]: raise Bad('switch table written outside its setup')
            if s.collect is not None:
                if isinstance(v, tuple) and v[0] == 'fc': v = v[1]
                if isint(v):
                    for i in range(0, size, 4): s.tab[p + off_ + i] = (4, v >> 8 * i & 0xffffffff)
                else: s.tab[p + off_] = (size, v)
        elif p is None: s.issue('store to unknown address', ad)
        elif p[0] == 'bin' or p[0] == 'off' or p[0] == 'idx':
            s.want(p)
        else:
            p = s.lv(p); M = st[1]; key = ('pk', p); a, b = M.get(key, (0, (None, None)))[1]
            if off_ == 12: a = v
            elif off_ == 0 and size == 8: b = v[1] if isinstance(v, tuple) and v[0] == 'fc' else v
            elif off_ == 0 and size == 16:
                M.pop(key, None); s.node(st, ad, 'set', (p, s.half(v)), None); return
            elif off_ == 8 and size == 8 and isint(v): a = v >> 32
            elif off_ == 8: return
            else: raise Bad('poke %d %d' % (off_, size))
            if a is not None and b is not None:
                M.pop(key, None); r = mkval(a, b)
                if r is None: raise Bad('poke kind %s' % (a,))
                s.node(st, ad, 'set', (p, r), None)
            else:
                M[key] = (0, (a, b))
                if a in (5, 0xffffff) and off_ == 12: M.pop(key); s.node(st, ad, 'set', (p, ('undef',)), None)
    def half(s, v):
        if isint(v): return mkval(v >> 96, v & (1 << 64) - 1)
        return v
    def load(s, st, p, off_, size, ad):
        if isinstance(p, tuple) and p[0] == 'res': p = ('sp', RES)
        if isinstance(p, tuple):
            if p[0] == 'sp':
                k = p[1] + off_; M = st[1]; x = M.get(k)
                if x and x[0] == size:
                    if size == 8 and isinstance(x[1], tuple) and x[1][0] == 'phi' and isint(x[1][2]) and s.I[s.at[ad]][3][0] == 'd': raise Split((x[1][1], x[1][2]))
                    return x[1]
                if size == 16:
                    v = s.slot(M, k); return v
                if size == 8 and x and x[0] == 4:
                    y = M.get(k + 4)
                    if y and isint(x[1]) and isint(y[1]): return x[1] | y[1] << 32
                if x and isint(x[1]) and size < x[0]: return x[1] & (1 << 8 * size) - 1
                for b in (k, k - 8, k - 12):
                    if M.get(b, (0,))[0] == 16: return s.part(M[b][1], k - b, size)
                if size == 8 and k not in s.rvs: s.rvs.add(k); s.grew = True
                return ('lost', k)
            if p[0] in ('self', 'global', 'inst') and off_ == 0 or p[0] == 'other': return ('vt', p)
            if p[0] == 'phi' and off_ == 0 and size == 8 and s.peek_vt(ad): s.want(p)
            if p[0] == 'vt': return ('vf', p[1], off_)
            if p[0] == 'argv': return ('arg', off_ // 8)
            if p[0] == 'strp': return ('cstr', p[1])
            if p[0] == 'idx' and p[1] == ('argv',) and not phis_in(p): return ('argi', p[2])
            if p[0] in ('idx', 'bin', 'off'): s.want(p)
            return s.part(p, off_, size)
        if isint(p):
            t = p + off_
            if t in s.tab:
                x = s.tab[t]
                if not isint(x[1]): 
                    if x[0] == size: return x[1]
                    raise Bad('table read')
                return x[1] if size <= 4 else x[1] | s.tab.get(t + 4, (4, 0))[1] << 32
            for q, d in ((t, 0), (t - 12, 12), (t - 8, 8)):
                if q in STR: return {0: ('strp', STR[q]), 12: 1, 8: 1 << 32 if size == 8 else 0}[d]
            if '___swcase' in sym(t)[1] and '__ZGV' not in sym(t)[1]: return 0
            if t == EPS: return ('fc', d2b(1e-5))
        return Lift.load(s, st, p, off_, size, ad)
    def peek_vt(s, ad):
        """Is this load the first half of an indirect call?"""
        i = s.at[ad]; return any(x[2] == 'blr' for x in s.I[i:i + 8])
    def part(s, v, o, size):
        """Part of an RValue held as one value."""
        if isinstance(v, tuple):
            b = None
            if v[0] == 'fc': b = (v[1], 0)
            elif v[0] == 'undef': b = (0, 5)
            elif v[0] == 'str': b = (('strp', v[1]), 1)
            if b:
                if o == 0 and size == 8: return b[0]
                if o == 12: return b[1]
                if o == 8 and size == 8: return b[1] << 32
        return ('field', v, o)
    # --- recording
    def node(s, st, ad, kind, args, out):
        if s.rec is not None: s.rec.append((ad, kind, args, s.levels(st)))
        return ('t', ad)
    def levels(s, st):
        c = st[1].get('ctx', (0, CTX0))[1]
        if not c or not isinstance(c[0], tuple): raise Bad('with nesting')
        return tuple(x for x in c if x[2] is None or st[1].get(('live', x[2]), (0, 0))[1] != 0)
    def stale(s, st, ad):
        """A result is about to be replaced: forget copies of the previous one."""
        if not any(a <= ad <= b for a, b in s.loops): return
        t = ('t', ad)
        for d in st:
            for k in [k for k, v in d.items() if (v if d is st[0] else v[1]) == t or isinstance(v, tuple) and t in walk(v)]: 
                if d is st[0]: d[k] = ('lost', 'old')
                else: d[k] = (d[k][0], ('lost', 'old'))
    # --- calls
    def call(s, st, nm, ad):
        R, M = st; x = lambda i: R.get(i)
        def clobber(ret):
            for r in list(R):
                if isint(r) and r < 19 or isinstance(r, tuple) and not 8 <= r[1] < 16: del R[r]
            R[0] = ret; R['d', 0] = ret
        def out(p, v):
            if isinstance(p, tuple) and p[0] in ('sp', 'res'):
                k = RES if p[0] == 'res' else p[1]
                if k not in s.rvs: s.rvs.add(k); s.grew = True
                s.store(st, ('sp', k), 0, 16, v, ad)
            elif isint(p) and s.collect is not None: s.tab[p] = (16, v)
            else: s.node(st, ad, 'set', (s.lv(p), v), None)
        def vals(argc, argv):
            if not isint(argc) or argc > 400: raise Bad('argument count')
            if argc == 0: return []
            if isinstance(argv, tuple) and argv[0] in ('bin', 'phi'): s.want(argv)
            return [s.val(st, s.load(st, argv, 8 * i, 8, ad)) for i in range(argc)]
        if nm in ('___clang_call_terminate', '__Unwind_Resume', '___stack_chk_fail'): return 'stop'
        if nm.startswith('__Z') and re.match(r'__Z\d+gml_', nm):
            f = re.match(r'__Z(\d+)(.*)', nm); f = f[2][:int(f[1])]
            argc, dst = x(3), x(2); a = vals(argc, x(4)); s.stale(st, ad); t = s.node(st, ad, 'script', (f, *a), 1); out(dst, t); clobber(dst); return
        if not nm.startswith('__Z'):
            if nm == '___cxa_guard_acquire': clobber(1); return
            if nm in SKIP: clobber(None); return
            if nm.lstrip('_') in ('fmod', 'floor', 'ceil', 'pow', 'sin', 'cos', 'sqrt', 'fabs', 'round'):
                n = nm.lstrip('_'); a = [R.get(('d', i)) for i in range(2 if n in ('fmod', 'pow') else 1)]; s.stale(st, ad); clobber(s.node(st, ad, 'call', ({'fabs': 'abs', 'pow': 'power'}.get(n, n), *a), 1)); return
            raise Bad('C function ' + nm)
        f, this, sret, ps = sig(nm); regs = []; ii = fi = 0
        if this: regs.append(x(0)); ii = 1
        for p in ps:
            if p in 'ip': regs.append(x(ii)); ii += 1
            else: regs.append(R.get(('d', fi))); fi += 1
        ps = ('p' if this else '') + ps; V = lambda i: s.num(regs[i]) if ps[i] == 'i' else regs[i] if ps[i] == 'f' else s.val(st, regs[i])
        if f in SKIP or f == 'YYError' or f == 'D2': clobber(None); return 'stop' if f == 'YYError' else None
        if f == 'C2' and 'YYLocalArgs' in nm:  # a function that assigns to its own arguments
            if not (isinstance(regs[0], tuple) and regs[0][0] == 'sp' and isint(regs[2])): raise Bad('local arguments')
            s.node(st, ad, 'localargs', (regs[2],), None); s.store(st, regs[0], 0, 4, regs[2], ad); s.store(st, regs[0], 8, 8, ('argv',), ad); clobber(None); return
        if f in SAME: clobber(V(0)); return
        if f in ARITH:
            v = (ARITH[f], V(0), V(1)); s.stale(st, ad); d = x(8); t = s.node(st, ad, 'op', v, 1); out(d, t); clobber(d); return
        if f == 'ng': d = x(8); v = V(0); s.stale(st, ad); t = s.node(st, ad, 'neg', (v,), 1); out(d, t); clobber(d); return
        if f in INPLACE or f in ('pp', 'mm'):
            b = V(1) if f in INPLACE else 1; op = INPLACE.get(f) or ('+' if f == 'pp' else '-'); d = regs[0]
            if isinstance(d, tuple) and d[0] in ('sp', 'res'): v = V(0); s.stale(st, ad); out(d, s.node(st, ad, 'op', (op, v, b), 1))
            else: s.node(st, ad, 'inplace', (op, s.lv(d), b), None)
            clobber(d); return
        if f in CMPS: v = (CMPS[f], V(0), V(1)); s.stale(st, ad); clobber(s.node(st, ad, 'cmp', v, 1)); return
        if f == 'YYCompareVal': v = (V(0), V(1)); s.stale(st, ad); clobber(s.node(st, ad, 'compare', v, 1)); return
        if f in ('aS', '__localCopy', 'C2', 'YYSetString', 'COPY_RValue'):
            if f == 'C2' and len(regs) > 2: s.stale(st, ad); t = s.node(st, ad, 'method', (regs[2], regs[1]), 1); out(regs[0], t); clobber(regs[0]); return
            v = V(1); d = regs[0]
            if isinstance(d, tuple) and d[0] not in ('sp', 'res'): s.node(st, ad, 'set', (s.lv(d), v), None)
            elif isinstance(v, tuple) and v[0] in ('ref', 'el'): s.stale(st, ad); out(d, s.node(st, ad, 'read', (v,), 1))
            elif isint(v): v &= (1 << 64) - 1; s.store(st, d, 0, 8, v, ad); s.store(st, d, 8, 4, 0, ad); s.store(st, d, 12, 4, 10, ad)  # a 64-bit whole number
            else: out(d, v)
            clobber(d); return
        if f == 'ix':
            b = V(0); i = V(1); clobber(('el', b, s.num(i))); return
        if f == 'ARRAY_LVAL_RValue':
            d = regs[0]; i = s.num(regs[1])
            if isinstance(d, tuple) and d[0] in ('sp', 'res'):
                v = V(0)
                if not (isinstance(v, tuple) and v[0] == 'arr'): s.stale(st, ad); t = s.node(st, ad, 'toarray', (v,), 1); v = ('arr', t); out(d, v)
                clobber(('el', v, i))
            else: clobber(('el', s.lv(d), i))
            return
        if f in ('Variable_GetValue_Direct', 'Variable_GetBuiltIn_Direct', 'YYGML_Variable_GetValue', 'YYGML_ErrCheck_Variable_GetValue'):
            i, n, k = regs[:3]; n = s.name(n)
            if 'Direct' not in f: i = ('obj', s.val(st, i) if not isint(i) else s32(i))
            else: s.inst(i)
            r = ('ref', i, n, 'B' if 'BuiltIn' in f else 16); k = s.num(k)
            if k != 0x80000000: r = ('el', r, k)
            s.stale(st, ad); t = s.node(st, ad, 'read', (r,), 1); out(regs[3], t); clobber(1); return
        if f in ('Variable_SetValue_Direct', 'Variable_SetBuiltIn_Direct', 'YYGML_Variable_SetValue', 'Variable_SetValue'):
            i, n, k = regs[:3]; n = s.name(n)
            if 'Direct' not in f: i = ('obj', s.val(st, i) if not isint(i) else s32(i))
            r = ('ref', i, n, 'B' if 'BuiltIn' in f else 24); k = s.num(k)
            if k != 0x80000000: r = ('el', r, k)
            s.node(st, ad, 'set', (r, V(3)), None); clobber(1); return
        if f == 'YYGML_FindInstance': clobber(('inst', ('obj', s.val(st, regs[0]) if not isint(regs[0]) else s32(regs[0])))); return
        if f == 'YYGML_GetStaticObject': clobber(('inst', ('static',))); return  # function-level `static` variables
        if f == 'YYSetScriptRef':
            t = s.node(st, ad, 'method', (regs[1], regs[2]), 1); out(regs[0], t); clobber(regs[0]); return
        if f == 'YYGML_NewWithIterator':
            it, ps_, po, _ = regs[:4]; v = V(3)
            if not all(isinstance(q, tuple) and q[0] == 'sp' for q in (it, ps_, po)): raise Bad('with state')
            ctx = M.get('ctx', (0, CTX0))[1]
            s.stale(st, ad); s.node(st, ad, 'with', (v,), 1)
            M['w', it[1]] = (0, (s.load(st, ps_, 0, 8, ad), s.load(st, po, 0, 8, ad)))
            s.store(st, ps_, 0, 8, ('self', ad), ad); s.store(st, po, 0, 8, ('other', ad), ad)
            M['ctx'] = (0, ctx + ((('self', ad), ('other', ad), it[1]),)); M['live', it[1]] = (0, 1)
            for z in range(0, 40, 8): s.store(st, it, z, 8, ('iter', ad), ad)
            clobber(('count', ad, it[1])); return
        if f == 'YYGML_WithIteratorNext':
            clobber(('next', ad, regs[0][1])); return
        if f == 'YYGML_DeleteWithIterator':
            k = regs[0][1]
            if ('w', k) not in M or 'ctx' not in M or not isinstance(M['ctx'][1], tuple) or M['ctx'][1][0] == 'phi': raise Bad('with nesting')
            s.node(st, ad, 'endwith', (M.get(('live', k), (0, 0))[1],), None)
            a, b = M['w', k][1]; s.store(st, regs[1], 0, 8, a, ad); s.store(st, regs[2], 0, 8, b, ad); M['ctx'] = (0, M['ctx'][1][:-1]); clobber(None); return
        if f == 'YYGML_CallLegacyFunction':
            n = regs[4]; n = n[1] if isinstance(n, tuple) and n[0] == 'func' else s.want(n)
            a = vals(regs[3], regs[5]); s.stale(st, ad); t = s.node(st, ad, 'call', (n, *a), 1); out(regs[2], t); clobber(regs[2]); return
        if f in ('YYGML_SetObjectConstructorName', 'YYGML_SetStaticObject'): clobber(None); return
        if f.startswith('YYGML_') or f in EXTRA:
            n = f.replace('YYGML_', ''); r = list(regs); p = ps; k = OUT.get(f); o = None
            conv = lambda q, w: q if w == 'f' else s.num(q) if w == 'i' else s.cstr(q) if isint(q) else s.val(st, q)
            if k is not None: o = r.pop(k); p = p[:k] + p[k + 1:]
            if 'P9CInstance' in nm: r = r[1:]; p = p[1:]
            if 'P9CInstanceS0' in nm: r = r[1:]; p = p[1:]
            if n == 'array_get': r = r[:2]
            if 'PP' in nm: a = [conv(q, w) for q, w in zip(r[:-2], p)] + vals(r[-2], r[-1])
            else: a = [conv(q, w) for q, w in zip(r, p)]
            n = {'BUFFER_Write': 'buffer_write', 'StringByteAt': 'string_byte_at'}.get(n, n)
            if n == 'array_set': s.node(st, ad, 'set', (('el', s.lv(regs[0]) if isinstance(regs[0], tuple) and regs[0][0] != 'sp' else a[0], a[1]), a[2]), None); clobber(None); return
            s.stale(st, ad); t = s.node(st, ad, 'call', (n, *a), 1)
            if o is not None: out(o, t)
            clobber(o if o is not None else t); return
        raise Bad('helper ' + nm)
    def cstr(s, p):
        if p in STR or p == UNDEF or p in s.tab: return s.val(None, p)
        o = off(p)
        if 'String' in sym(p)[1] or 'str' in secname(p): return ('str', D[o:D.index(b'\0', o)].decode('utf8', 'surrogateescape'))
        return s.val(None, p)
    def num(s, i): return s32(i) if isint(i) and i != 0x80000000 else i
    def name(s, n):
        if isinstance(n, tuple) and n[0] == 'var': return n[1]
        s.want(n)
    def inst(s, i):
        if isinstance(i, tuple) and i[0] in ('self', 'other', 'global', 'inst'): return i
        s.want(i)
    def lv(s, p):
        """A pointer that is written through."""
        if isinstance(p, tuple):
            if p[0] == 'phi': s.want(p)
            if p[0] == 'field' and p[2] == 0: return s.lv(p[1])
            if p[0] == 'el':
                if isinstance(p[1], tuple) and p[1][0] in ('phi', 'el', 'field'): s.lv(p[1])
                return p
            if p[0] in ('ref', 'arg', 'arr', 't'): return p
        raise Bad('write to %s' % (str(p)[:60]))
    # --- control flow
    def step(s, st, ad, m, o):
        R, M = st; f0 = o.split(',')[0]
        if m[:2] == 'b.' or m in ('cbz', 'cbnz', 'tbz', 'tbnz'):
            f = [z.strip() for z in o.split(',')]; t = int(f[-1][1:], 16); nx = ad + 4
            c = R.get('fl') if m[1] == '.' else 0 if f[0] in ('wzr', 'xzr') else R.get(int(f[0][1:]))
            return s.branch(st, ad, m, f, c, t, nx)
        if m == 'br':
            v = R.get(int(o[1:]))
            if isint(v): return [v]
            s.want(v)
        if m == 'blr':
            v = R.get(int(o[1:])); inst = R.get(0); var = R.get(1)
            if ad - s.a < 0x60 and not (isinstance(v, tuple) and v[0] == 'vf'): return  # stack probe of a function with a large frame
            if isinstance(v, tuple) and v[0] == 'vf':
                inst = s.inst(inst); r = ('ref', inst, s.name(var), v[2])
                for q in list(R):
                    if isint(q) and q < 19 or isinstance(q, tuple) and not 8 <= q[1] < 16: del R[q]
                R[0] = r; return
            s.want(v)
        if m == 'fmov' and f0[0] == 'd' and ', x' in o and isinstance(R.get(int(o.split(', x')[1]) if o.split(', x')[1].isdigit() else -1), tuple) and R[int(o.split(', x')[1])][0] == 'phi': s.want(R[int(o.split(', x')[1])])
        if m == 'movk' and isinstance(R.get(int(f0[1:])), tuple): s.want(R[int(f0[1:])])
        if m == 'ret':
            v = s.slot(M, RES); s.node(st, ad, 'ret', (('undef',) if isinstance(v, tuple) and v[0] == 'lost' and v[1] == RES and RES not in M and RES + 12 not in M else v,), None); return []
        if m == 'brk': return []
        if m == 'b':
            t = int(o[1:], 16)
            if s.a <= t < s.e: return [t]
            if s.call(st, stubs.get(t) or sym(t)[1], ad) != 'stop':
                v = s.slot(M, RES); s.node(st, ad + 1, 'ret', (v if v[0:1] != ('lost',) else ('undef',),) if isinstance(v, tuple) else (v,), None)
            return []
        if m == 'csel':
            f = [z.strip() for z in o.split(',')]; g = lambda z: 0 if z in ('wzr', 'xzr') else R.get(int(z[1:])); c = ev(R.get('fl'))
            if c is not None: R[int(f[0][1:])] = g(f[1]) if cc(f[3], c) else g(f[2]); return
        if m == 'fmov' and f0[0] == 's' and '#' in o: R['d', int(f0[1:])] = ('fc', d2b(float(o.split('#')[1]))); return
        if m == 'fcvt':
            f = o.split(', '); v = R.get(('d', int(f[1][1:]))); R['d', int(f[0][1:])] = v; return
        r = Lift.step(s, st, ad, m, o)
        if f0 and f0[0] in 'ds' and f0[1:].isdigit() and m not in ('str', 'stur', 'stp', 'fcmp'):
            for z in [q.strip() for q in o.split(',')][:2 if m == 'ldp' else 1]:
                k = ('d', int(z[1:])); v = R.get(k)
                if isint(v): R[k] = ('fc', v if z[0] == 'd' else d2b(f32(v)))
        elif f0 and f0[0] in 'xw' and f0[1:].isdigit() and isinstance(R.get(int(f0[1:])), tuple) and R[int(f0[1:])][0] == 'bin' and m[:2] not in ('st', 'ld'):
            v = ev(R[int(f0[1:])]); R[int(f0[1:])] = R[int(f0[1:])] if v is None else v & ((1 << 32) - 1 if f0[0] == 'w' else (1 << 64) - 1)
        elif f0 and f0[0] in 'xw' and m in ('fmov',):
            k = int(f0[1:]) if f0[1:].isdigit() else None; v = R.get(k)
            if isinstance(v, tuple) and v[0] == 'fc': R[k] = v[1]
        return r
    def issue(s, k, ad): s.issues[k, ad] = 1
    def op(s, ad, x):
        if x[0] == 'getref': return
    def branch(s, st, ad, m, f, c, t, nx):
        R, M = st
        if c is None: raise Bad('branch on nothing')
        k = m[2:] if m[1] == '.' else None
        # freeing checks and the stack guard decide nothing in GML
        if k and c[0] == 'tst' and c[2] == 0x46: return [t] if k == 'eq' else [nx]
        w = list(walk(c)); mem = [q for q in w if q[0] == 'mem']
        if mem:
            if k == 'ne' and c[0] == 'cmp' and len(mem) == 2: return [nx]
            g = mem[0][1]
            if '__ZGV' in sym(g)[1]:
                ini, go = (t, nx) if m in ('tbz', 'cbz') else (nx, t)
                if g not in s.inited: s.init(st, ini); s.inited.add(g)
                return [go]
            raise Bad('memory test ' + sym(g)[1][:50])
        kinds = [q for q in w if q[0] == 'field' and q[2] == 12]
        if kinds:
            if k and c[0] == 'bin' or c[0] == 'bin' and c[-1] == 0x46: return [t] if m == 'cbz' else [nx]  # needs no freeing
            if k == 'eq' and c[0] == 'tst': return [nx]      # not known to be a number: use the general conversion
            if k == 'ne' and c[0] == 'cmp' and c[2] == 1: return [nx]  # used as text: take it as a string
            raise Bad('type test %s %s' % (m, str(c)[:60]))
        if any(q[0] == 'strp' for q in w): return [t] if m == 'cbnz' else [nx]
        if any(q[0] == 'iter' for q in w): return [t] if m == 'cbz' else [nx]
        if m == 'cbz' and isinstance(c, tuple) and c[0] == 'field' and c[2] == 0: return [nx]
        v = ev(c)
        if v is not None:
            if k: return [t] if cc(k, v) else [nx]
            b = v == 0 if m[:2] == 'cb' else not v >> int(f[1][1:], 0) & 1
            return [t] if b == (m[-2] != 'n') else [nx]
        if any(q[0] in ('bin',) and q[1] in ('madd', '+', '-') and phis_in(q) for q in w) and not any(q[0] == 't' for q in w):
            q = phis_in(c)[0]; q = (q[1], q[2])
            if q not in s.never: s.soft.add(q); raise Split(q)
        if s.rec is not None: s.rec.append((ad, 'if', (m if not k else 'b.' + k, c, int(f[1][1:], 0) if m[:2] == 'tb' else None), s.levels(st)))
        cnt = [q for q in w if q[0] in ('count', 'next')]
        if cnt:
            q = cnt[0]; s2 = (dict(R), dict(M)); s2[1]['live', q[2]] = (0, 0)
            # which way means "no (more) instances"?
            z = ev(c, {q: 0}); dn = cc(k, z) if k else (z == 0) == (m[-2] != 'n')
            return [(t, s2), (nx, st)] if dn else [(t, st), (nx, s2)]
        return [t, nx]
    def init(s, st, ad):
        st = (dict(st[0]), dict(st[1])); rec, s.rec = s.rec, None; s.collect = True
        try:
            for _ in range(20000):
                i = s.at.get(ad)
                if i is None: return
                _, z, m, o = s.I[i]
                if m == 'bl' and 'guard_release' in (stubs.get(int(o[1:], 16)) or ''): return
                if m == 'b': ad = int(o[1:], 16); continue
                r = s.step(st, ad, m, o); ad = (r[0][0] if isinstance(r[0], tuple) else r[0]) if r else ad + 4
            raise Bad('table setup')
        finally: s.rec = rec; s.collect = None
    collect = None
    # --- fixpoint
    def key(s, t, st):
        ks = s.split.get(t)
        if not ks: return (t, ())
        r = tuple((k, s.at_key(st, k)) for k in sorted(ks, key=str))
        for k, v in r:
            if (t, k) in s.soft and (not isint(v) or v > 2000):  # a real loop counter, not a compiled constant loop
                s.soft.discard((t, k)); s.never.add((t, k)); ks.discard(k); raise Again
        return (t, r)
    def at_key(s, st, k):
        if isinstance(k, tuple) and k[0] == 'm':
            if k[1] in s.rvs: return s.slot(st[1], k[1])
            return st[1].get(k[1], (0, None))[1]
        return st[0].get(k)
    def merge(s, t, old, new):
        ch = False; A, B = old[0], new[0]; C = {}
        def phi(k, p, q):
            if p == q: return p
            for x, y in ((p, q), (q, p)):
                if isinstance(x, tuple) and x[0] == 'arg' and (y == UNDEF or y == ('undef',)): return x
            if isinstance(p, tuple) and p[0] == 'phi' and p[1] == t: return p
            return ('phi', t, k)
        for k, a in A.items():
            if k not in B: ch = True; continue
            v = phi(k, a, B[k]); C[k] = v; ch |= v != a
        A, B = old[1], new[1]; E = {}
        cover = set()
        for k in s.rvs:
            x = A.get(k); cover.update((k, k + 4, k + 8, k + 12))
            if x and x[0] == 16 and x == B.get(k): E[k] = x; continue
            a, b = s.slot(A, k), s.slot(B, k)
            if a == b: v = a
            elif isinstance(a, tuple) and a[0] == 'lost': v = a
            elif isinstance(b, tuple) and b[0] == 'lost': v = b
            else: v = phi(('m', k), a, b)
            ch |= v != a
            if not (isinstance(v, tuple) and v[0] == 'lost') or v[1] == 'old': E[k] = (16, v)
            else:  # half-written: keep the parts both sides agree on
                def halves(X):
                    e = X.get(k)
                    if e and e[0] == 16: return (e[1] if e[1][0] == 'fc' else ('field', e[1], 0), {'fc': 0, 'undef': 5, 'str': 1}.get(e[1][0])) if isinstance(e[1], tuple) else (None, None)
                    v = e[1] if e and e[0] == 8 else ('fc', e[1] | X[k + 4][1] << 32) if e and e[0] == 4 and isint(e[1]) and X.get(k + 4, (0,))[0] == 4 and isint(X[k + 4][1]) else None
                    if isinstance(v, tuple) and v[0] == 'phi' and isint(v[2]): raise Split((v[1], v[2]))
                    y = X.get(k + 12); return v, y[1] if y and y[0] == 4 and isint(y[1]) else None
                (x, kx), (y, ky) = halves(A), halves(B)
                if x is not None and y is not None: E[k] = (8, phi(('m', k), x, y))
                if kx is not None and kx == ky: E[k + 12] = (4, kx)
                ch |= any(A.get(o) != E.get(o) for o in (k, k + 4, k + 8, k + 12))
        for k, a in A.items():
            if k in cover: continue
            b = B.get(k)
            if b is None or a[0] != b[0]: ch = True; continue
            v = phi(('m', k), a[1], b[1]); E[k] = (a[0], v); ch |= v != a[1]
        return ch, (C, E)
    def block(s, key, st, seen=None):
        ad = key[0]
        while True:
            i = s.at.get(ad)
            if i is None: return []
            _, z, m, o = s.I[i]; s.now = ad; suc = s.step(st, ad, m, o); ad += 4
            if suc is not None: return [x if isinstance(x, tuple) else (x, st) for x in suc]
            if ad in s.leaders: return [(ad, st)]
    def run2(s):
        R = {0: ('self', 0), 1: ('other', 0), 2: ('res',), 3: ('argc',), 4: ('argv',), 'sp': ('sp', 0)}
        for i in range(19, 31): R[i] = ('saved', i)
        for i in range(8, 16): R['d', i] = ('saved', i)
        T1 = time.time(); k0 = (s.a, ()); seen = {k0: (R, {})}; work = [(s.a, 0, k0)]; queued = {k0}; n = 0
        while work:
            b = heapq.heappop(work)[2]; queued.discard(b); n += 1; st = (dict(seen[b][0]), dict(seen[b][1]))
            if n > 60000: raise Bad('did not settle')
            if time.time() - T1 > LIMIT: raise Bad('took too long')
            try: suc = s.block(b, st)
            except Split as e:  # abandon this path, keep looking for others to split, then start over
                q = e.args[0]
                if q[1] in s.split[q[0]]: raise Bad('cannot split %x %s' % q)
                s.todo.add(q); continue
            except Bad as e: s.bad = s.bad or e; continue
            for t, x in suc:
                if t not in s.leaders: s.leaders.add(t)
                try: k = s.key(t, x); mg = s.merge(t, seen[k], x) if k in seen else None
                except Split as e:
                    q = e.args[0]
                    if q[1] in s.split[q[0]]: raise Bad('cannot split %x %s' % q)
                    s.todo.add(q); continue
                if k not in seen:
                    seen[k] = (dict(x[0]), dict(x[1])); heapq.heappush(work, (t, n, k)); queued.add(k); n += 1
                    if len(seen) > 30000: raise Bad('too many copies')
                else:
                    ch, j = mg
                    if ch:
                        seen[k] = j
                        if k not in queued: n += 1; heapq.heappush(work, (t, n, k)); queued.add(k)
        s.seen = seen
    def final(s):
        """Record each block once from its settled state: nodes, and per successor the state on that edge."""
        s.blocks = {}
        for k, st0 in s.seen.items():
            st = (dict(st0[0]), dict(st0[1])); s.rec = []; suc = s.block(k, st)
            s.blocks[k] = (s.rec, [(s.key(t, x), x) for t, x in suc])
        s.rec = None
EXTRA = set()
def secname(a):
    for x in secs:
        if x[2] <= a < x[2] + x[3]: return x[0]
    return ''
def job(g):
    t = time.time(); R = lambda *a: (g[1], *a, time.time() - t)
    try: f = Fn(*g); return R(None, len(f.blocks), f.tries, sum(len(b[0]) for b in f.blocks.values()))
    except Bad as e: return R(str(e), 0, 0, 0)
    except Exception as e:
        import traceback; tb = traceback.extract_tb(e.__traceback__)[-1]; return R('CRASH %s %s:%d' % (repr(e)[:80], tb.name, tb.lineno), 0, 0, 0)
if __name__ == '__main__':
    from multiprocessing import Pool
    GG = G[::int(sys.argv[1])] if len(sys.argv) == 2 else [g for g in G if any(w in g[1] for w in sys.argv[2:])] if len(sys.argv) > 2 else G; t = time.time(); r = []
    with Pool(6) as p:
        for x in p.imap_unordered(job, sorted(GG, key=lambda g: g[0] - end(g[0])), 1):
            r.append(x)
            if time.time() - t > 80: print('stopped early'); break
    ok = [x for x in r if x[1] is None]; print(len(ok), '/', len(r), 'ok;', sum(x[4] for x in ok), 'nodes', sum(x[2] for x in ok), 'blocks; most passes', max([x[3] for x in ok] + [0]), '%.0fs' % (time.time() - t))
    print('slowest', [(x[0][5:45], round(x[5], 1), x[3], x[2]) for x in sorted(r, key=lambda x: -x[5])[:6]])
    C = Counter(re.sub(r'0x\w+|\b[0-9a-f]{6,}\b|\d{3,}', 'N', x[1])[:110] for x in r if x[1]); ex = {}
    for x in r:
        if x[1]: ex[re.sub(r'0x\w+|\b[0-9a-f]{6,}\b|\d{3,}', 'N', x[1])[:110]] = x[0]
    for k, v in C.most_common(30): print(v, k, '|', ex[k][:60])
