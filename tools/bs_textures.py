"""Extract the texture pages and pack them as 8-bit paletted pages for the Vita Butterscotch build.

python tools/bs_textures.py DATA.WIN textures.bin              0.9.84: PNG pages inside the data file, written as WP8
python tools/bs_textures.py DATA.WIN textures.bin PAGES_DIR    1.2: pages exported by tools/yyc/export_pages.csx, written as WP9

textures.p8 layout (little endian): 'WP8\0', page count, then per page: width, height, zlib size, offset;
WP9\0 is the same with a second count after the page count, and after the page table that many palette sprites (page, x, y, w, h),
each followed by its RGBA pixels. Those are cleared on the page itself, so the palettes cannot use up the page's 256 colours.
page data = 256 RGBA palette entries followed by width*height swizzled 8-bit indices, zlib-compressed.
"""
import io, struct, sys, zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import numpy as np
from PIL import Image
Image.MAX_IMAGE_PIXELS = None

def pages(path):
    d = Path(path).read_bytes(); o = 8; U = lambda a: struct.unpack_from("<I", d, a)[0]
    while d[o:o+4] != b"TXTR": o += 8 + U(o + 4)
    b = o + 8; n = U(b); out = []
    for i in range(n):
        e = U(b + 4 + 4 * i); size = 0
        p = next(U(e + 4 * k) for k in range(8) if U(e + 4 * k) > e and d[U(e + 4 * k):U(e + 4 * k) + 4] == b"\x89PNG")
        out.append(np.array(Image.open(io.BytesIO(d[p:])).convert("RGBA")))
    return out

def key_colours(P, data):
    """Palette sprites on page 1 are 63x5: column 0 holds the colours that the shader looks up, so they must stay exact."""
    d = Path(data).read_bytes(); U = lambda a: struct.unpack_from("<I", d, a)[0]; H = lambda a: struct.unpack_from("<H", d, a)[0]
    o = 8
    while d[o:o+4] != b"TPAG": o += 8 + U(o + 4)
    rects = []
    for i in range(U(o + 8)):
        e = U(o + 12 + 4 * i); x, y, w, h = (H(e + 2 * k) for k in range(4))
        if (w, h) == (63, 5): rects.append((H(e + 20), x, y))
    assert rects, "palette sprites not found"
    print("palette sprites", rects)
    keys = np.unique(np.concatenate([P[p][y:y+5, x:x+63].copy().view("<u4").ravel() for p, x, y in rects]))
    first = np.unique(np.concatenate([P[p][y:y+5, x].copy().view("<u4").ravel() for p, x, y in rects]))
    return keys, first

def reduce(col, n, soft, hard, limit=256):
    """Merge the least visible colours into their nearest neighbours until "limit" are left. Returns old index -> new index."""
    v = col.view(np.uint8).reshape(-1, 4).astype(np.float64); weight = n.astype(np.float64)
    weight[np.isin(col, soft)] += 1e4; fixed = np.isin(col, hard) | (v[:, 3] == 0)
    alive = np.ones(len(col), bool); to = np.arange(len(col)); worst = 0
    order = np.argsort(weight)
    if len(col) > 1000:  # far too many for pairwise merging: keep the 200 most used, spread the rest
        keep = np.zeros(len(col), bool); keep[order[-200:]] = True; keep |= fixed
        rest = np.where(~keep)[0]; im = Image.fromarray(v[rest, :3].astype(np.uint8)[None])
        q = im.quantize(limit - int(keep.sum()), method=Image.Quantize.MEDIANCUT); lab = np.array(q)[0]
        for k in np.unique(lab):
            m = rest[lab == k]; mean = np.average(v[m], axis=0, weights=weight[m]); head = m[np.argmin(((v[m] - mean) ** 2).sum(1))]; to[m] = head
        return to, float(np.abs(v - v[to]).max())
    while alive.sum() > limit:
        ids = np.where(alive)[0]; D = ((v[ids, None] - v[None, ids]) ** 2).sum(2) + 1e-3; np.fill_diagonal(D, np.inf)
        al = v[ids, 3]; part = (al > 0) & (al < 255)  # only partly transparent colours may take another transparency
        D[(al[:, None] != al[None]) & ~(part[:, None] & part[None])] = np.inf
        near = D.argmin(1); cost = D[np.arange(len(ids)), near] * weight[ids]; cost[fixed[ids]] = np.inf
        k = cost.argmin(); src, dst = ids[k], ids[near[k]]; worst = max(worst, float(np.abs(v[src] - v[dst]).max()))
        to[to == src] = dst; alive[src] = False; weight[dst] += weight[src]
    return to, worst

def morton(idx):
    """Vita swizzled order for a square power-of-two page: y in the even bits, x in the odd bits."""
    size = idx.shape[0]; assert idx.shape == (size, size) and size & (size - 1) == 0
    r = np.arange(size, dtype=np.uint32); spread = np.zeros(size, np.uint32)
    for b in range(size.bit_length() - 1): spread |= ((r >> b) & 1) << (2 * b)
    out = np.empty(size * size, np.uint8); out[(spread[:, None] | (spread[None] << 1)).ravel()] = idx.ravel(); return out

def palettes(P, data):
    """The two 81x10 palette sprites of 1.2: (page, x, y, w, h, pixels). Column 0 holds the colours that the shader looks up."""
    d = Path(data).read_bytes(); U = lambda a: struct.unpack_from("<I", d, a)[0]; H = lambda a: struct.unpack_from("<H", d, a)[0]
    o = 8
    while d[o:o+4] != b"TPAG": o += 8 + U(o + 4)
    out = []
    for i in range(U(o + 8)):
        e = U(o + 12 + 4 * i); x, y, w, h = (H(e + 2 * k) for k in range(4)); p = H(e + 20)
        if (w, h) == (81, 10): out.append((p, x, y, w, h, P[p][y:y+h, x:x+w].copy())); P[p][y:y+h, x:x+w] = 0
    assert len(out) == 2, "palette sprites not found"
    return out

def pack(a, soft, hard):
    v = a.reshape(-1, 4).copy(); v[v[:, 3] == 0] = 0
    col, idx, n = np.unique(v.view("<u4").ravel(), return_inverse=True, return_counts=True)
    to, worst = reduce(col, n, soft, hard) if len(col) > 256 else (np.arange(len(col)), 0.0)
    used, inv = np.unique(to, return_inverse=True); assert len(used) <= 256, len(used)
    changed = int(n[to != np.arange(len(col))].sum()); final = col[used]; index = inv[idx].astype(np.uint8)
    pal = np.zeros(256, "<u4"); pal[:len(final)] = final
    z = zlib.compress(pal.tobytes() + morton(index.reshape(a.shape[:2])).tobytes(), 6)
    return len(col), len(final), changed, worst, z

def convert(data, output, pages_dir=None):
    if pages_dir:
        d = Path(pages_dir); P = [np.array(Image.open(d / f"{i}.png").convert("RGBA")) for i in range(len(list(d.glob("*.png"))))]
        rects = palettes(P, data); hard = np.unique(np.concatenate([r[5][:, 0].copy().view("<u4").ravel() for r in rects])); soft = hard
        extra = b"".join(struct.pack("<5I", *r[:5]) for r in rects) + b"".join(r[5].tobytes() for r in rects); head = b"WP9\0" + struct.pack("<II", len(P), len(rects))
    else:
        P = pages(data); soft, hard = key_colours(P, data); extra = b""; head = b"WP8\0" + struct.pack("<I", len(P))
    with ThreadPoolExecutor(4) as ex: R = list(ex.map(lambda a: pack(a, soft, hard), P))
    off = len(head) + 16 * len(P) + len(extra); tab = b""
    for i, (a, (before, after, changed, worst, z)) in enumerate(zip(P, R)):
        if len(P) < 20 or changed: print(f"page {i}: {before} -> {after} colours, {changed} pixels changed, largest step {worst:.0f}/255, {len(z) >> 10} KB")
        tab += struct.pack("<4I", a.shape[1], a.shape[0], len(z), off); off += len(z)
    Path(output).write_bytes(head + tab + extra + b"".join(r[4] for r in R)); print("wrote", off >> 10, "KB,", sum(a.shape[0] * a.shape[1] for a in P) >> 20, "MB of pages")

if __name__ == "__main__": convert(*sys.argv[1:4])
