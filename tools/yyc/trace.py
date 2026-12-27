"""Do the translated 1.2 functions behave like the original 0.9.84 bytecode?

Both versions run in a small VM with the same invented inputs; every call and variable write must match, in order.
A number may differ when it is the same asset (sprite, object, ...) under its new index; those are collected so the
translated code can be used inside 0.9.84. python tools/yyc/trace.py [NAME...]
"""
import re, sys, os, pickle, zlib, time
from collections import Counter, defaultdict
HERE = os.path.dirname(os.path.abspath(__file__)); Y = os.path.join(HERE, '../../build/yyc')
class Stop(Exception): pass
class Num(float):
    __slots__ = ('at',)
def num(x, at): n = Num(x); n.at = at; return n
class Sym:
    """An invented value: a number that can also stand for text or an array."""
    __slots__ = ('id', 'n')
    def __init__(s, id, n): s.id = id; s.n = n
def H(*a): return zlib.crc32(repr(a).encode('utf8', 'surrogatepass'))
def assets(v):
    t = defaultdict(set); names = {}
    for l in open(f'{Y}/asm{v}/_assets.txt', encoding='utf8'):
        k, i, n = l.rstrip('\n').split('\t')
        if k in ('object', 'sprite', 'sound', 'font', 'room', 'shader', 'script', 'background', 'path'): t[int(i)].add((k, n))
    return t
A84, A12 = assets('84'), assets('12')
def parse(lines):
    code = []; lab = {}
    for l in lines:
        if not l or l[0] == '.': continue
        if l[0] == ':': lab[l[1:]] = len(code); continue
        op, _, arg = l.partition(' '); code.append((op, arg))
    return code, lab
def body84(name):
    """Assembly of an event, or of a script's own part inside its gml_GlobalScript_ entry."""
    if name.startswith('gml_Script_'):
        p = f'{Y}/asm84/gml_GlobalScript_{name[11:]}.asm'
        if not os.path.exists(p): return None
        t = open(p, encoding='utf8').read(); m = re.search(r'^> ' + re.escape(name) + r' \(.*\n', t, re.M)
        if not m: return None
        e = re.match(r'(?s).*?^:\[0\]\nb \[(\d+)\]', t, re.M); t = t[m.end():]
        n = re.search(r'^> ', t, re.M)
        if n: t = t[:n.start()]
        elif e: t = t[:t.index('\n:[%s]\n' % e[1]) + 1]
        return split(t)
    p = f'{Y}/asm84/{name}.asm'
    return split(open(p, encoding='utf8').read()) if os.path.exists(p) else None
def split(t):  # strings may contain line breaks only as escapes
    return t.replace('\r', '').split('\n')
def unq(s):
    m = re.match(r'"((?:[^"\\]|\\.)*)"', s, re.S); s = m[1]
    return re.sub(r'\\(.)', lambda m: {'n': '\n', 'r': '\r', 't': '\t'}.get(m[1], m[1]), s, flags=re.S)
class VM:
    def __init__(s, lines, seed, limit=6000):
        s.code, s.lab = parse(lines); s.seed = seed; s.st = []; s.loc = {}; s.mem = {}; s.log = []; s.calls = Counter(); s.limit = limit; s.ctx = ['self']; s.env = []; s.cov = set(); s.arrs = 0
    def sym(s, *id): return Sym(id, float((0, 1, 2, 3, 5, 1, 0, 7, 40, 12)[H(s.seed, *id) % 10]))
    def n(s, v):
        if isinstance(v, Sym): return v.n
        if isinstance(v, str): return float(H(v) % 97)
        if isinstance(v, tuple): return 0.0
        return v
    def txt(s, v):
        if isinstance(v, str): return v
        if isinstance(v, Sym): return '<%s>' % (v.id,)
        return ('%d' % v if v == int(v) else '%.2f' % v) if isinstance(v, (int, float)) else str(v)
    def who(s, i):
        if isinstance(i, Sym): return i.id
        if isinstance(i, float) or isinstance(i, int):
            i_ = int(i)
            if i_ == -1: return s.ctx[-1]
            if i_ == -2: return s.ctx[-2] if len(s.ctx) > 1 else 'other'
            if i_ == -5: return 'global'
            return ('obj', i_ if i_ < 0 or i_ > 99999 else 0)  # object numbers are compared through the log
        return i
    def key(s, w, n): return (w, n)
    def get(s, k):
        if k not in s.mem: s.mem[k] = s.sym(*k)
        return s.mem[k]
    def index(s, a, i):
        i = int(s.n(i))
        if isinstance(a, Sym): k = ('el', a.id, i); return s.get(k)
        if isinstance(a, tuple) and a[0] == 'arr': k = ('el', a[1], i); return s.mem.get(k, s.sym(*k))
        return s.sym('el', s.txt(a), i)
    def base(s, a): return a.id if isinstance(a, Sym) else a[1] if isinstance(a, tuple) else ('v', s.txt(a))
    def run(s):
        ip = 0; st = s.st; steps = 0; end = len(s.code)
        while ip < end:
            steps += 1
            if steps > s.limit: raise Stop
            at = ip; op, arg = s.code[ip]; ip += 1; s.cov.add(at); o = op.split('.')[0]
            if o in ('pushi', 'push', 'pushloc', 'pushglb', 'pushbltn'):
                if op == 'push.s': st.append(unq(arg)); continue
                if op in ('pushi.e', 'push.e', 'push.i', 'push.d', 'push.l'):
                    st.append(('fn', arg[10:]) if arg[0] == '[' else num(float(arg), at)); continue
                m = re.match(r'(?:\[(\w+)\])?(-?\w+)\.(\w+)', arg); mode, w, n = m.groups()
                if mode in ('array', 'arraypushaf', 'arraypopaf'):
                    i = st.pop(); w = st.pop(); w_ = int(w) if isinstance(w, float) else w
                    if w_ == -9: w = st.pop()
                    if w_ == -7: a = s.loc.get(n, ('arr', ('loc', n)))
                    elif w_ == -15: st.append(s.get(('arg', int(s.n(i))))); continue
                    else: s.ref(w, n); a = s.get(s.key(s.who(w), n))
                    st.append(s.index(a, i) if mode == 'array' else ('el', s.base(a), int(s.n(i)))); continue
                if mode == 'stacktop': st.pop(); w = st.pop(); s.ref(w, n); st.append(s.get(s.key(s.who(w), n))); continue
                if w == 'local': st.append(s.loc.get(n, ('undefined',))); continue
                if n.startswith('argument') and n[8:].isdigit(): st.append(s.get(('arg', int(n[8:])))); continue
                if n == 'undefined': st.append(('undefined',)); continue
                if w == 'builtin': st.append(s.get(('builtin', n))); continue
                if w not in ('self', 'other', 'global'): s.ref(num(float(w), at), n); w = float(w)
                else: w = {'self': -1.0, 'other': -2.0, 'global': -5.0}[w]
                st.append(s.get(s.key(s.who(w), n))); continue
            if o == 'pop':
                m = re.match(r'(?:\[(\w+)\])?(-?\w+)\.(\w+)', arg); mode, w, n = m.groups()
                if mode == 'array':
                    if op == 'pop.i.v': v = st.pop(); i = st.pop(); w = st.pop()
                    else: i = st.pop(); w = st.pop(); w2 = st.pop() if isinstance(w, float) and w == -9 else None; w = w2 if w2 is not None else w; v = st.pop()
                    w_ = int(w) if isinstance(w, float) else w
                    if w_ == -7:
                        a = s.loc.get(n)
                        if not isinstance(a, (tuple, Sym)) or a == ('undefined',): s.arrs += 1; a = s.loc[n] = ('arr', ('new', s.arrs))
                    else: a = s.get(s.key(s.who(w), n)); s.write((w, n, s.n(i)), v)
                    s.mem['el', s.base(a), int(s.n(i))] = v; continue
                if mode == 'stacktop':
                    if op == 'pop.i.v': v = st.pop(); st.pop(); w = st.pop()
                    else: st.pop(); w = st.pop(); v = st.pop()
                    s.mem[s.key(s.who(w), n)] = v; s.write((w, n), v); continue
                v = st.pop()
                if w == 'local': s.loc[n] = v; continue
                if w == 'arg': s.mem['arg', int(n[8:])] = v; continue
                if w == 'builtin': s.mem['builtin', n] = v; s.write(('builtin', n), v); continue
                w = {'self': -1.0, 'other': -2.0, 'global': -5.0}.get(w) if w in ('self', 'other', 'global') else num(float(w), at)
                s.mem[s.key(s.who(w), n)] = v; s.write((w, n), v); continue
            if o == 'popz': st.pop(); continue
            if o == 'conv': 
                if op.endswith('.b') and isinstance(st[-1], (Sym, str, tuple)): st[-1] = float(s.n(st[-1]) > 0.5)
                elif op == 'conv.v.i' and False: pass
                continue
            if o == 'dup':
                if op == 'dup.i':
                    k = int(arg.split()[0]) + 1; st.extend(st[-k:]) if len(arg.split()) == 1 else None
                    if len(arg.split()) > 1: raise Stop
                    if k == 5: del st[-5:]; st.extend(st[-2:])  # five words: a value and an index
                else: st.append(st[-1])
                continue
            if o == 'b': ip = s.lab[arg]; continue
            if o in ('bt', 'bf'):
                if bool(s.n(st.pop())) == (o == 'bt'): ip = s.lab[arg]
                continue
            if o == 'cmp': b = st.pop(); a = st.pop(); st.append(float(s.cmp(a, b, arg))); continue
            if o in ('add', 'sub', 'mul', 'div', 'rem', 'mod', 'and', 'or', 'xor', 'shl', 'shr'):
                b = st.pop(); a = st.pop(); st.append(s.arith(o, a, b)); continue
            if o == 'neg': st.append(-s.n(st.pop())); continue
            if o == 'not': st.append(float(not s.n(st.pop()))); continue
            if o == 'call':
                m = re.match(r'(.+)\(argc=(\d+)\)', arg); n = m[1]; a = [st.pop() for _ in range(int(m[2]))]; st.append(s.call(n, a)); continue
            if o == 'pushenv':
                w = st.pop()
                if isinstance(w, float) and w == -9: w = st.pop()
                s.note('with', [w]); k = H(s.seed, 'with', len(s.log)) % 3 if not (isinstance(w, float) and w in (-1, -2)) else 1
                if k == 0: s.env.append([0, s.ctx]); ip = s.lab[arg]; continue
                s.env.append([k, s.ctx]); s.wn = getattr(s, 'wn', 0) + 1; s.ctx = s.ctx + [('inst', s.wn)] ; continue
            if o == 'popenv':
                e = s.env[-1]
                if arg != '<drop>' and e[0] > 1: e[0] -= 1; s.wn += 1; s.ctx = e[1] + [('inst', s.wn)]; ip = s.lab[arg]; continue
                s.env.pop(); s.ctx = e[1]; continue
            if o == 'pushaf': i = st.pop(); a = st.pop(); st.append(s.index(s.arr(a), i)); continue
            if o == 'pushac': i = st.pop(); a = s.arr(st.pop()); st.append(('el', s.base(a), int(s.n(i)))); continue
            if o == 'popaf':
                i = st.pop(); a = s.arr(st.pop()); v = st.pop(); s.mem['el', s.base(a), int(s.n(i))] = v; s.write(('el', s.n(i)), v); continue
            if o == 'exit': s.log.append(('exit',)); return
            if o == 'ret': s.note('ret', [st.pop()]); return
            if o in ('setowner',): st.pop(); continue
            if o == 'savearef': s.saved = (st.pop(), st.pop()); st.extend(reversed(s.saved)); continue
            if o == 'restorearef': continue
            raise Stop(op)
    def arr(s, a):
        if isinstance(a, tuple) and a[0] == 'el': return s.get(a)
        return a
    def ref(s, w, n): 
        if isinstance(w, Num): s.log.append(('read', (w, w.at), n))
    def write(s, k, v): s.note('write', list(k) + [v])
    def note(s, what, a): s.log.append((what, *[(x, x.at) if isinstance(x, Num) else (x.id, None) if isinstance(x, Sym) else (x, None) for x in a]))
    def call(s, n, a):
        if n == '@@NewGMLArray@@': s.arrs += 1; return ('arr', ('new', s.arrs))
        if n == '@@This@@': return -1.0
        if n == '@@Other@@': return -2.0
        if n in ('real', 'int64'): return s.n(a[0])
        n = n.replace('colour', 'color'); s.note('call ' + n, a); s.calls[n] += 1; r = s.sym('ret', n, s.calls[n])
        return r
    def cmp(s, a, b, k):
        if isinstance(a, Sym) and isinstance(b, str) or isinstance(b, Sym) and isinstance(a, str):
            q = a if isinstance(a, Sym) else b; t = b if isinstance(b, str) else a
            c = 0 if H(s.seed, q.id, t) & 1 else 1
        elif isinstance(a, str) and isinstance(b, str): c = (a > b) - (a < b)
        elif isinstance(a, str) != isinstance(b, str): c = 1
        elif a == ('undefined',) or b == ('undefined',): c = 0 if a == b else 1
        else: x, y = s.n(a), s.n(b); c = (x > y + 1e-5) - (x < y - 1e-5)
        return {'EQ': c == 0, 'NEQ': c != 0, 'LT': c < 0, 'LTE': c <= 0, 'GT': c > 0, 'GTE': c >= 0}[k]
    def arith(s, o, a, b):
        if o == 'add' and (isinstance(a, str) or isinstance(b, str)): return s.txt(a) + s.txt(b)
        a, b = s.n(a), s.n(b)
        if o == 'add': return a + b
        if o == 'sub': return a - b
        if o == 'mul': return a * b
        if o == 'div': return a / b if b else 0.0
        if o == 'rem': return float(int(a / b)) if b else 0.0
        if o == 'mod': return float(abs(a) % abs(b)) * (1 if a >= 0 else -1) if b else 0.0
        a, b = int(a), int(b); return float({'and': a & b, 'or': a | b, 'xor': a ^ b, 'shl': a << (b & 31), 'shr': a >> (b & 31)}[o])
def same(x, y, remap):
    if len(x) != len(y): return False
    for p, q in zip(x, y):
        if p == q: continue
        if isinstance(p, tuple) and isinstance(q, tuple) and len(p) == 2 and len(q) == 2:
            a, b = p[0], q[0]
            if isinstance(a, (float, int)) and isinstance(b, (float, int)) and not isinstance(a, bool):
                if abs(a - b) <= 1e-4 * max(1, abs(a)): continue
                if a == int(a) and b == int(b) and {n for n in A84.get(int(a), ())} & {n for n in A12.get(int(b), ())} and q[1] is not None: remap[q[1]] = int(a); continue
                return False
            if a == b: continue
        return False
    return True
def compare(name, new, runs=24):
    """-> (verdict, detail, remap of number at instruction, share of instructions executed)"""
    old = body84(name)
    if old is None: return 'only in 1.2', None, {}, 0
    remap = {}; cov = set(); n = 1
    for seed in range(runs):
        a, b = VM(old, seed), VM(new, seed)
        for v in (a, b):
            try: v.run()
            except Stop as e:
                if e.args: return 'unsupported ' + str(e), None, {}, 0
        cov |= b.cov; n = len(b.code)
        cut = a.log[-1:] and a.log[-1][0] not in ('exit', 'ret'); la = [x for x in a.log if x[0] != 'read']; lb = [x for x in b.log if x[0] != 'read']
        ends = lambda l: l[:-1] if l and l[-1] == ('exit',) else l
        la, lb = ends(la), ends(lb)
        for i, (x, y) in enumerate(zip(la, lb)):
            if not same(x, y, remap): return 'different', (seed, i, x, y), remap, len(cov) / n
        if len(la) != len(lb) and max(len(la), len(lb)) < 300: return 'different', (seed, min(len(la), len(lb)), (la + [None])[len(lb)] if len(la) > len(lb) else None, (lb + [None])[len(la)] if len(lb) > len(la) else None), remap, len(cov) / n
        ra = [x for x in a.log if x[0] == 'read']; rb = [x for x in b.log if x[0] == 'read']
        for x in ra:
            for y in rb:
                if x[2] == y[2] and x[1][0] != y[1][0]: same(x, y, remap)
    return 'same', None, remap, len(cov) / max(n, 1)
def job(x):
    try: return x[0], *compare(x[0], x[1])
    except Exception as e:
        import traceback; tb = traceback.extract_tb(e.__traceback__)[-1]; return x[0], 'CRASH %s %d' % (repr(e)[:60], tb.lineno), None, {}, 0
if __name__ == '__main__':
    P = pickle.load(open(Y + '/asm12.pkl', 'rb')); t = time.time()
    if len(sys.argv) > 1:
        for n in sys.argv[1:]: r = job((n, P[n][0])); print(n, r[1], r[2], r[3], '%.0f%%' % (100 * r[4]))
        sys.exit()
    from multiprocessing import Pool
    W = [(n, v[0]) for n, v in P.items() if isinstance(v[0], list) and not n.startswith('gml_GlobalScript_')]
    with Pool(6) as p: R = list(p.imap_unordered(job, W, 8))
    pickle.dump(R, open(Y + '/trace.pkl', 'wb')); C = Counter(r[1] for r in R)
    print('%.0fs' % (time.time() - t), C.most_common(12)); same_ = [r for r in R if r[1] == 'same']; print('average share of instructions run in matching functions: %.0f%%' % (100 * sum(r[4] for r in same_) / max(1, len(same_))))
    K = Counter(); ex = {}
    for r in R:
        if r[1] == 'different': k = (str(r[2][2] and r[2][2][0])[:40], str(r[2][3] and r[2][3][0])[:40]); K[k] += 1; ex.setdefault(k, (r[0], r[2]))
    for k, v in K.most_common(14): print(v, k, str(ex[k])[:260])
