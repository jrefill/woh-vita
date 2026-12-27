"""Prototype: read the 1.2 compiled GML (ARM64) back into GameMaker-level operations.

python tools/yyc/lift.py            coverage over every function
python tools/yyc/lift.py NAME...    print the operations of matching functions
Follows the value of every register and stack slot through a function. Anything it cannot explain is an "issue".
"""
import sys, re, struct
from collections import Counter
from functools import lru_cache
from macho import *
from capstone import Cs, CS_ARCH_ARM64, CS_MODE_ARM
md = Cs(CS_ARCH_ARM64, CS_MODE_ARM); md.skipdata = True
UNDEF = next(a for a, n in S if n == '_g_undefined'); GLOBAL = next(a for a, n in S if n == '_g_pGlobal'); EPS = next(a for a, n in S if n == '_g_GMLMathEpsilon')

@lru_cache(None)
def signature(n):
    """(has this, returns by x8, 'i'/'f' per parameter, 'p' pointer) from a mangled name."""
    s = n[2:] if n.startswith('__Z') else ''; this = s[1:2] == 'N'; const = False
    if not s: return None
    s = n[3:]
    if s[0] == 'N':
        s = s[1:].lstrip('K'); s = re.sub(r'^(\d+)', lambda m: m[1], s); m = re.match(r'\d+', s); k = int(m[0]); s = s[m.end() + k:]; this = True
    m = re.match(r'\d+', s)
    if m: nm = s[m.end():m.end() + int(m[0])]; s = s[m.end() + int(m[0]):]
    else: nm = s[:2]; s = s[2:]
    if this: s = s[1:] if s[:1] == 'E' else s
    out = []; i = 0
    while i < len(s):
        ptr = False
        while s[i] in 'PRKO': ptr |= s[i] != 'K'; i += 1
        if s[i] == 'S': j = s.index('_', i); i = j + 1; out.append('p')
        elif s[i] == 'F':
            d = 0
            while True:
                d += (s[i] == 'F') - (s[i] == 'E'); i += 1
                if d == 0: break
            out.append('p')
        elif s[i].isdigit(): m = re.match(r'\d+', s[i:]); i += m.end() + int(m[0]); out.append('p' if ptr else 'i')
        elif s[i] == 'v': i += 1
        else: out.append('p' if ptr else 'f' if s[i] in 'fd' else 'i'); i += 1
    sret = nm in ('pl', 'mi', 'ml', 'dv', 'rm', 'ng') and not this
    return nm, this, sret, ''.join(out)

def flt(v): return struct.unpack('<d', struct.pack('<Q', v & (1 << 64) - 1))[0]
def isint(v): return isinstance(v, int)

class Lift:
    def __init__(s, a, n):
        s.a, s.e, s.n = a, end(a), n; s.I = list(md.disasm_lite(D[off(a):off(s.e)], a)); s.at = {x[0]: i for i, x in enumerate(s.I)}
        s.issues = Counter(); s.phis = set(); s.ops = {}; s.run()
    def issue(s, k, ad): s.issues[k, ad] = 1
    # --- memory
    def store(s, st, p, off_, size, v, ad):
        if isinstance(p, tuple) and p[0] == 'sp':
            k = p[1] + off_; M = st[1]
            for o in range(k - 7, k + size):
                if o in M and o + M[o][0] > k: del M[o]
            if isint(v) and size == 8: M[k] = (4, v & 0xffffffff); M[k + 4] = (4, v >> 32 & 0xffffffff)
            elif isint(v) and size == 16: s.store(st, p, off_, 8, v, ad); s.store(st, p, off_ + 8, 8, v >> 64, ad)
            else: M[k] = (size, v)
        elif isint(p): pass  # stack trace and current-instance bookkeeping
        elif p is None: s.issue('store to unknown address', ad)
        else: s.op(ad, ('poke', p, off_, size, v))
    def load(s, st, p, off_, size, ad):
        if isinstance(p, tuple):
            if p[0] == 'sp':
                k = p[1] + off_; M = st[1]; x = M.get(k)
                if x and x[0] == size: return x[1]
                if size == 8 and x and x[0] == 4:
                    y = M.get(k + 4)
                    if y and isint(x[1]) and isint(y[1]): return x[1] | y[1] << 32
                if x and isint(x[1]) and size < x[0]: return x[1] & (1 << 8 * size) - 1
                for b in (k, k - 8, k - 12):
                    if M.get(b, (0,))[0] == 16: return ('field', M[b][1], k - b)
                return ('lost', k)  # differs between paths: fine for free tests, an issue anywhere else
            if p[0] in ('self', 'global', 'inst') and off_ == 0: return ('vt', p)
            if p[0] == 'vt': return ('vf', p[1], off_)
            if p[0] == 'argv': return ('arg', off_ // 8)
            if p[0] == 't' and off_ == 0 and size == 8: return ('field', p, 0)
            return ('field', p, off_)
        if isint(p):
            t = p + off_
            if t == GLOBAL: return ('global',)
            if t == EPS: return ('eps',)
            sa, sn = sym(t)
            m = re.match(r'_g_(VAR|FUNC|Script)_(.*)', sn)
            if m and t - sa == 8: return (m[1].lower(), m[2])
            o = off(t)
            if o is not None and not t >= 0x101961340 or o is not None and 'constArg' in sn: return int.from_bytes(D[o:o + size], 'little')
            return ('mem', t)
        return None
    def op(s, ad, x): s.ops.setdefault(ad, []); s.ops[ad] = [x] if x[0] != 'poke' or not s.ops[ad] else s.ops[ad] + [x] if x not in s.ops[ad] else s.ops[ad]
    # --- calls
    def call(s, st, nm, ad):
        R, M = st; x = lambda i: R.get(i); need = []
        if nm.startswith('__Z') and re.match(r'__Z\d+gml_', nm):
            argc = x(3); argv = x(4)
            args = [s.load(st, argv, 8 * i, 8, ad) for i in range(argc)] if isint(argc) and argc < 40 and argc else [] if argc == 0 else None
            if args is None: s.issue('script call with unknown argument count', ad); args = []
            need = [x(0), x(2)] + args; o = ('call', re.sub(r'^__Z\d+|P9CInstance.*', '', nm), x(0), x(2), args)
        elif nm == '___clang_call_terminate' or nm == '__Unwind_Resume' or nm == '___stack_chk_fail': return 'stop'
        elif not nm.startswith('__Z'): o = ('c', nm)
        else:
            f, this, sret, ps = signature(nm); regs = []; ii = fi = 0
            if this: regs.append(x(0)); ii = 1
            for p in ps:
                if p in 'ip': regs.append(x(ii)); ii += 1
                else: regs.append(R.get(('d', fi))); fi += 1
            if f in ('FREE_RValue__Pre', 'PushContextStack', 'PopContextStack', 'YYFree'): regs = [0 if r is None else r for r in regs]
            need = list(regs)
            if f == 'YYGML_CallLegacyFunction' or 'PP' in nm and ps[-1:] == 'p' and len(regs) > 1 and isint(regs[-2] if f != 'YYGML_CallLegacyFunction' else regs[3]):
                argc, argv = (regs[3], regs[5]) if f == 'YYGML_CallLegacyFunction' else (regs[-2], regs[-1])
                if f != 'YYGML_NewWithIterator' and f != 'YYGML_DeleteWithIterator' and f != 'YYGML_WithIteratorNext':
                    if isint(argc) and argc < 200: need += (a := [s.load(st, argv, 8 * i, 8, ad) for i in range(argc)]); regs = regs + [a]
                    else: s.issue('call with unknown argument count: ' + f, ad)
            if sret:
                need.append(x(8)); regs = [x(8)] + regs
                if isinstance(x(8), tuple) and x(8)[0] == 'sp': s.store(st, x(8), 0, 16, ('rv', ad), ad)
            o = (f, *regs)
            outs = {'Variable_GetValue_Direct': 3, 'Variable_GetBuiltIn_Direct': 3, 'YYGML_Variable_GetValue': 3, 'YYGML_ErrCheck_Variable_GetValue': 3, 'YYSetScriptRef': 0, 'aS': 0, 'YYGML_array_get': 0, 'pL': 0, 'mI': 0, 'dV': 0, 'pp': 0, 'mm': 0, 'YYGML_CallLegacyFunction': 2, 'YYGML_array_set': 0, 'YYGML_choose': 0, 'YYGML_min': 0, 'YYGML_max': 0, 'YYGML_ds_grid_get': 0, '__localCopy': 0}
            k = outs.get(f); out = regs[k] if k is not None and k < len(regs) else None
            if isinstance(out, tuple) and out[0] == 'sp': s.store(st, out, 0, 16, ('rv', ad), ad)
            if f == 'YYGML_NewWithIterator':
                it, ps_, po, _ = regs[:4]
                if all(isinstance(q, tuple) and q[0] == 'sp' for q in (it, ps_, po)):
                    M['w', it[1]] = (0, (s.load(st, ps_, 0, 8, ad), s.load(st, po, 0, 8, ad)))
                    s.store(st, ps_, 0, 8, ('self', ad), ad); s.store(st, po, 0, 8, ('other', ad), ad)
                    for z in range(0, 40, 8): s.store(st, it, z, 8, ('iter', ad), ad)
                else: s.issue('with loop state', ad)
            if f == 'YYGML_DeleteWithIterator' and isinstance(regs[0], tuple) and ('w', regs[0][1]) in M:
                a, b = M[('w', regs[0][1])][1]; s.store(st, regs[1], 0, 8, a, ad); s.store(st, regs[2], 0, 8, b, ad)
        if any(v is None for v in need): s.issue('unknown argument: ' + str(o[0] if o[0] != 'call' else 'script call'), ad)
        s.note(need); s.op(ad, o)
        for r in list(R):
            if isint(r) and r < 19 or isinstance(r, tuple) and not 8 <= r[1] < 16: del R[r]
        R[0] = R['d', 0] = ('t', ad)
        if o[0] in ('call', 'YYGML_CallLegacyFunction'): R[0] = o[3]
        if o[0] in ('aS', 'pL', 'mI', 'dV', '__localCopy'): R[0] = o[1]
        if o[0] in ('YYGML_FindInstance', 'YYGML_GetStaticObject'): R[0] = ('inst', o[1:])
    def note(s, vals):
        for v in vals:
            if isinstance(v, tuple):
                if v[0] == 'phi': s.phis.add(v)
                elif v[0] == 'lost': s.issue('value lost where paths meet', s.now)
                else: s.note([w for w in v[1:] if isinstance(w, tuple)])
    # --- one instruction; returns list of successors or None to fall through
    def step(s, st, ad, m, o):
        s.now = ad; R, M = st; f = [z.strip() for z in re.split(r',\s*(?![^\[]*\])', o)] if o else []
        def reg(z):
            if z in ('xzr', 'wzr'): return 0
            if z == 'sp': return R.get('sp')
            return R.get(int(z[1:])) if z[0] in 'xw' else R.get(('d', int(z[1:])))
        def put(z, v):
            if z in ('xzr', 'wzr'): return
            if isint(v) and z[0] == 'w': v &= 0xffffffff
            R['sp' if z == 'sp' else int(z[1:]) if z[0] in 'xw' else ('d', int(z[1:]))] = v
        def val(z): return int(z[1:], 0) if z[0] == '#' and '.' not in z else ('f', float(z[1:])) if z[0] == '#' else reg(z)
        def shifted(i):
            v = val(f[i])
            if len(f) > i + 1:
                k = re.match(r'(lsl|asr|lsr|sxtw|uxtw|sxtb|uxtb|and)(?: #(\d+))?', f[i + 1]); n = int(k[2] or 0)
                if isint(v): return v << n
                return ('sh', v, n) if v is not None and n else v
            return v
        def add(a, b, sg=1):
            if isint(a) and isint(b): return a + sg * b
            if isinstance(a, tuple) and a[0] in ('sp', 'argvp', 'off') and isint(b): return (a[0], a[1] + sg * b, *a[2:])
            if a is None or b is None: return None
            if isint(b) and a[0] == 'argv': return ('argvp', b)
            return ('bin', '+' if sg > 0 else '-', a, b)
        def addr(z):
            k = re.match(r'\[(\w+)(?:, (.*))?\]$', z.rstrip('!')); b = reg(k[1])
            if not k[2]: return b, 0, k[1]
            if k[2][0] == '#': return b, int(k[2][1:], 0), k[1]
            q = k[2].split(', '); i = reg(q[0]); n = int(re.search(r'#(\d+)', q[1])[1]) if len(q) > 1 and '#' in q[1] else 0
            if isint(i): return b, i << n, k[1]
            return ('idx', b, i, n), 0, k[1]
        size = lambda z: {'x': 8, 'w': 4, 'd': 8, 's': 4, 'q': 16}[z[0]]
        if m == 'nop': return
        if m == 'mov' or m == 'fmov' or m == 'movi': v = val(f[1].split('.')[0] if '.' in f[1] and f[1][0] == 'v' else f[1]); v = struct.unpack('<Q', struct.pack('<d', v[1]))[0] if isinstance(v, tuple) and v[0] == 'f' else v; put(f[0].split('.')[0], v & (1 << (64 if f[0][0] in 'xdv' else 32)) - 1 if isint(v) else v)
        elif m == 'movk': v = reg(f[0]); n = int(f[2].split('#')[1]) if len(f) > 2 else 0; put(f[0], v & ~(0xffff << n) | int(f[1][1:], 0) << n if isint(v) else None)
        elif m in ('adrp', 'adr'): put(f[0], int(f[1][1:], 16))
        elif m == 'add': put(f[0], add(reg(f[1]), shifted(2)))
        elif m == 'sub': put(f[0], add(reg(f[1]), shifted(2), -1))
        elif m in ('ldr', 'ldur', 'ldrb', 'ldrh', 'ldrsw', 'ldaprb', 'ldp'):
            d = f[:2] if m == 'ldp' else f[:1]; b, k, bn = addr(f[len(d)]); z = 1 if m[-1] == 'b' else 2 if m == 'ldrh' else 4 if m == 'ldrsw' else size(d[0])
            pre = len(f) > len(d) + 1
            for q in d:
                if isinstance(b, tuple) and b[0] == 'idx' and isint(b[1]): v = ('table', b[1], z, b[2])
                else: v = s.load(st, b, k, z, ad)
                if isinstance(b, tuple) and b[0] == 'argvp': v = ('arg', (b[1] + k) // 8)
                put(q, v); k += z
            if pre: put(bn, add(reg(bn), int(f[-1][1:], 0)))
        elif m in ('str', 'stur', 'stp', 'strb', 'strh'):
            d = f[:2] if m == 'stp' else f[:1]; b, k, bn = addr(f[len(d)]); z = 1 if m == 'strb' else size(d[0])
            for q in d: s.store(st, b, k, z, reg(q), ad); k += z
            if o.endswith('!'): put(bn, add(b, k - z * len(d)))
            elif len(f) > len(d) + 1: put(bn, add(b, int(f[-1][1:], 0)))
        elif m in ('lsl', 'lsr', 'asr', 'and', 'orr', 'eor', 'madd', 'smulh', 'sdiv', 'fadd', 'fsub', 'fmul', 'fdiv', 'mul', 'fneg', 'scvtf', 'ucvtf', 'fcvtzs', 'fcvt', 'sxtw', 'fsqrt', 'fabs', 'msub', 'neg', 'mvn', 'bic', 'udiv', 'frintm', 'fcsel', 'csel', 'cset', 'csinc', 'fnmul', 'sxtb', 'uxtb', 'ubfx', 'ubfiz', 'sbfiz', 'sbfx', 'fmadd', 'cneg', 'adds', 'subs'):
            vs = [val(q) if q[0] in '#xwdsv' and q not in ('sxtw',) else q for q in f[1:]]
            if m == 'cset': vs = [f[1], R.get('fl')]
            elif 'sel' in m: vs.append(R.get('fl'))
            if m == 'lsl' and all(map(isint, vs)): v = vs[0] << vs[1]
            elif m == 'and' and all(map(isint, vs)): v = vs[0] & vs[1]
            elif m == 'orr' and all(map(isint, vs[:2])) and len(vs) == 2: v = vs[0] | vs[1]
            elif m == 'fcvt' and isint(vs[0]): v = struct.unpack('<Q', struct.pack('<d', struct.unpack('<f', struct.pack('<I', vs[0] & 0xffffffff))[0]))[0] if f[0][0] == 'd' else struct.unpack('<I', struct.pack('<f', flt(vs[0])))[0]
            else: v = None if None in vs else ('bin', m, *vs)
            put(f[0], v)
            if m in ('adds', 'subs'): R['fl'] = ('cmp', vs[0], vs[1])
        elif m in ('cmp', 'cmn', 'tst', 'fcmp'): R['fl'] = (m, val(f[0]), shifted(1) if f[1] != '#0.0' else 0)
        elif m == 'ccmp': R['fl'] = ('ccmp', R.get('fl'), val(f[0]), val(f[1]), f[2], f[3])
        elif m == 'bl':
            t = int(o[1:], 16)
            if s.call(st, stubs.get(t) or sym(t)[1], ad) == 'stop': return []
        elif m == 'blr':
            v = reg(o); inst = R.get(0); var = R.get(1)
            if isinstance(v, tuple) and v[0] == 'vf' and isinstance(var, tuple) and var[0] in ('var', 'phi') and inst is not None:
                r = ('ref', inst, var[1], v[2]); s.op(ad, ('getref', inst, var[1], v[2]))
            else: r = ('t', ad); s.issue('indirect call', ad)
            for q in list(R):
                if isint(q) and q < 19 or isinstance(q, tuple) and not 8 <= q[1] < 16: del R[q]
            R[0] = r
        elif m == 'ret': return []
        elif m == 'b':
            t = int(o[1:], 16)
            if s.a <= t < s.e: return [t]
            s.call(st, stubs.get(t) or sym(t)[1], ad); return []
        elif m[:2] == 'b.' or m in ('cbz', 'cbnz', 'tbz', 'tbnz'):
            c = R.get('fl') if m[1] == '.' else reg(f[0]); t = int(f[-1][1:], 16); nx = ad + 4
            if c is None or m[1] == '.' and (c[1] is None): s.issue('branch on unknown value', ad)
            # "does this temporary need freeing" tests decide nothing in GML
            if m == 'b.eq' and c and c[0] == 'tst' and c[2] == 0x46: return [t]
            s.note([c]); s.op(ad, ('if', m, c)); return [t, nx]
        elif m == 'br':
            v = reg(o); c = R.get('fl')
            try:
                _, _, base, (_, (_, tb, z, ix), sh) = v if v[2:] and isint(v[2]) else (0, 0, v[3], v[2]); n = c[2] + 1; assert isint(n) and n < 600
                s.op(ad, ('switch', ix, n)); return sorted({base + (int.from_bytes(D[off(tb + z * i):off(tb + z * i) + z], 'little') << sh) for i in range(n)})
            except Exception: s.issue('jump table', ad); return []
        elif m == 'brk': return []
        else:
            s.issue('instruction ' + m, ad)
            if f and f[0][0] in 'xwds' and f[0] != 'sp': put(f[0], None)
    def join(s, ad, old, new):
        ch = False; out = []
        for w, (A, B) in enumerate(zip(old, new)):
            C = {}
            for k in A:
                a = A[k]
                if k not in B: ch = True; continue
                b = B[k]
                if a == b: C[k] = a; continue
                if w and a[0] != b[0]: ch = True; continue
                p, q = (a[1], b[1]) if w else (a, b)
                if p is None or q is None: v = None
                elif isinstance(p, tuple) and p[0] == 'arg' and q == UNDEF: v = p
                elif isinstance(q, tuple) and q[0] == 'arg' and p == UNDEF: v = q
                else: v = ('phi', ad, k)
                v2 = (a[0], v) if w else v
                if v2 != a: ch = True
                C[k] = v2
            out.append(C)
        return ch, tuple(out)
    def run(s):
        R = {0: ('self', 0), 1: ('other', 0), 2: ('res',), 3: ('argc',), 4: ('argv',), 'sp': ('sp', 0)}
        for i in range(19, 31): R[i] = ('saved', i)
        for i in range(8, 16): R['d', i] = ('saved', i)
        tg = {s.a}; 
        for ad, z, m, o in s.I:
            if m[:2] in ('b.', 'cb', 'tb') or m == 'b': k = re.search(r'#(0x[0-9a-f]+)$', o); tg.add(int(k[1], 16)); tg.add(ad + 4)
        seen = {s.a: (R, {})}; work = [s.a]; n = 0
        while work:
            b = work.pop(); st = (dict(seen[b][0]), dict(seen[b][1])); n += 1; ad = b
            for k in [k for k in s.issues if k[1] in s.blk.get(b, ())] if hasattr(s, 'blk') else []: del s.issues[k]
            s.blk = getattr(s, 'blk', {}); done = s.blk[b] = set()
            if n > 40000: s.issue('did not settle', 0); break
            while True:
                i = s.at.get(ad)
                if i is None: suc = []; break
                _, z, m, o = s.I[i]; done.add(ad); suc = s.step(st, ad, m, o); ad += 4
                if suc is not None: break
                if ad in tg: suc = [ad]; break
            for t in suc:
                tg.add(t)
                if t not in seen: seen[t] = (dict(st[0]), dict(st[1])); work.append(t)
                else:
                    ch, j = s.join(t, seen[t], st)
                    if ch: seen[t] = j; work.append(t) if t not in work else None

def one(g):
    try: l = Lift(*g)
    except Exception as e: import traceback; return g[1], end(g[0]) - g[0], Counter({'crash ' + repr(e)[:60] + traceback.format_exc().splitlines()[-2][:0]: 1}), 0, 0
    return g[1], end(g[0]) - g[0], Counter(k[0] for k in l.issues), len(l.phis), len(l.ops)
if __name__ == '__main__':
    if len(sys.argv) > 1 and sys.argv[1] != '--every':
        for g in G:
            if any(w in g[1] for w in sys.argv[1:]):
                l = Lift(*g); print('##', g[1], dict(l.issues), len(l.phis))
                for ad in sorted(l.ops):
                    for x in l.ops[ad]:
                        if x[0] not in ('FREE_RValue__Pre', 'PushContextStack', 'PopContextStack', 'YYFree'): print(hex(ad)[-6:], x)
        sys.exit()
    from multiprocessing import Pool
    GG = G[::int(sys.argv[2])] if len(sys.argv) > 2 else G
    with Pool(5) as p: R = p.map(one, sorted(GG, key=lambda g: g[0] - end(g[0])), 2)
    ok = [r for r in R if not r[2]]; print(f'{len(ok)}/{len(R)} functions fully explained, {sum(r[1] for r in ok)/sum(r[1] for r in R):.1%} of the code; {sum(r[3] > 0 for r in ok)} need merged values; {sum(r[4] for r in R)} operations')
    C = Counter(); F = Counter(); ex = {}
    for r in R:
        for k, v in r[2].items(): C[k] += v; F[k] += 1; ex.setdefault(k, r[0])
    for k, v in F.most_common(25): print(v, 'functions', C[k], 'places', k, ex[k][:70])
