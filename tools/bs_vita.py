"""Install and run the Butterscotch build on the Vita (title WOHBS0984, data in ux0:data/wohbs).

python tools/bs_vita.py deploy
python tools/bs_vita.py run NAME [--until FRAME] [--shots 100,200] [--input "600 click .12 .7; ..."] [--timeout 200] [--keep]
Click positions are fractions of the screen; find them on PC with bs_run.py --game patched --window 960x544.
Add --12 for the 1.2 app (title WOHBS1200, data in ux0:data/wohbs12, files in build/butterscotch-vita12).
Launching fails if another app is open. Only WOHBS0984 is ever closed. Results go to build/butterscotch-vita/hw/NAME.*
"""
import argparse, contextlib, ftplib, io, sys, time, zipfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from vita_test import DEFAULT_HOST, DUMP_NAME, Payload, STAGING, Vita, VitaError
ROOT = Path(__file__).resolve().parent.parent; B = ROOT / "build/butterscotch-vita"; T = "WOHBS0984"; D = "ux0:/data/wohbs"; VPK = "WOH-Butterscotch.vpk"
if "--12" in sys.argv: sys.argv.remove("--12"); B = ROOT / "build/butterscotch-vita12"; T = "WOHBS1200"; D = "ux0:/data/wohbs12"; VPK = "WOH-Butterscotch-1.2.vpk"  # the 1.2 app
a = argparse.ArgumentParser(); a.add_argument("what", choices=["deploy", "run"]); a.add_argument("name", nargs="?", default="run")
a.add_argument("--until", type=int, default=-1); a.add_argument("--shots", default=""); a.add_argument("--input", default="")
a.add_argument("--timeout", type=int, default=200); a.add_argument("--diag", action="store_true", help="also save the surfaces and draw test shapes"); a.add_argument("--profile", type=int, default=0, help="log script timings every N frames"); a.add_argument("--allpages", action="store_true", help="load every texture page early on"); a.add_argument("--save", help="save.ito to start the scripted run with (needs --input)"); a.add_argument("--keep", action="store_true"); o = a.parse_args()
v = Vita(DEFAULT_HOST)

def deploy():
    with zipfile.ZipFile(B / VPK) as z, v.ftp() as ftp:
        package = Payload.from_vpk(z); app = f"ux0:/app/{T}"; have = v.manifest(ftp, app)
        if have is None and v.listing(ftp, app) is not None: raise VitaError(f"{app} exists but was not made by this tool")
        if v.manifest(ftp, D) is None and v.listing(ftp, D): raise VitaError(f"{D} exists but was not made by this tool")
        v.command(f"quit {T}", check=False)
        v.sync(ftp, D, Payload.from_folder(B / "data"))
        with contextlib.suppress(ftplib.error_perm): ftp.mkd(f"{D}/save")
        if have is not None and all(have.get(n) == h for n, h in package.hashes.items() if n.startswith("sce_sys/")): v.sync(ftp, app, package); return
        v.sync(ftp, f"{STAGING}/{T}", package)
    print(v.command(f"promote {STAGING}/{T}", timeout=600))
    with v.ftp() as ftp:
        if v.listing(ftp, app) is None: raise VitaError(f"the package did not land in {app}")

def run():
    out = B / "hw"; out.mkdir(exist_ok=True)
    v.command(f"quit {T}", check=False); time.sleep(1)
    with v.ftp() as ftp:
        for name, text in (("allpages.txt", "1" if o.allpages else ""), ("diag.txt", "1" if o.diag else ""), ("shots.txt", o.shots.replace(",", "\n")), ("input.txt", "\n".join(x.strip() for x in o.input.split(";"))), ("profile.txt", str(o.profile) if o.profile else ""), ("exit.txt", str(o.until) if o.until > 0 else "")):
            if text: ftp.storbinary(f"STOR {D}/{name}", io.BytesIO(text.encode() + b"\n"))
            else:
                with contextlib.suppress(ftplib.error_perm): ftp.delete(f"{D}/{name}")
        for name in v.listing(ftp, D):
            if name == "bs.log" or name.startswith("shot_"): ftp.delete(f"{D}/{name}")
        with contextlib.suppress(ftplib.error_perm): ftp.mkd(f"{D}/save_test")
        for name, facts in (v.listing(ftp, f"{D}/save_test") or {}).items():  # only scripted runs write here
            if facts.get("type") != "dir": ftp.delete(f"{D}/save_test/{name}")
        if o.save: ftp.storbinary(f"STOR {D}/save_test/save.ito", open(o.save, "rb"))
        dumps = {n for n in v.listing(ftp, "ux0:/data") if DUMP_NAME.fullmatch(n)}
    reply = v.command(f"launch {T}"); print(reply)
    t = time.time(); text = ""; new = set(); end = "timeout"
    while time.time() - t < o.timeout:
        time.sleep(5)
        try:
            with v.ftp() as ftp:
                new = {n for n in v.listing(ftp, "ux0:/data") if DUMP_NAME.fullmatch(n)} - dumps
                if "bs.log" in v.listing(ftp, D): text = v.read(ftp, f"{D}/bs.log").decode("utf8", "replace")
        except (OSError, *ftplib.all_errors): continue
        if not text and time.time() - t > 25 and "close the open app" in reply: raise VitaError("another app is open on the Vita")
        if new: end = "CRASH"; break
        if "Exiting at frame" in text: end = "reached last frame"; break
    took = time.time() - t
    if end == "timeout" and not o.keep:
        try: print("screen:", v.screenshot(out))
        except VitaError as e: print(e)
    if end == "CRASH": time.sleep(8)
    if not o.keep: v.command(f"quit {T}", check=False)
    (out / f"{o.name}.txt").write_text(text, "utf8"); lines = text.splitlines(); seen = {}
    print(f"{o.name}: {end} after {took:.0f}s")
    for l in lines:
        if any(k in l for k in ("Warning", "Error", "rror:")): seen[l[:200]] = seen.get(l[:200], 0) + 1
    for l, n in list(seen.items())[:25]: print(n, l)
    st = [l for l in lines if l.startswith("STAT")]; print("\n".join([l.replace("room ", "").split(" free vram")[0] for l in st[:: max(1, len(st) // 25)]])); print("last:", *lines[-4:], sep="\n  ")
    shots = []
    with v.ftp() as ftp:
        for n in new: v.download(ftp, f"ux0:/data/{n}", out / n); print("dump", n)
        for n in v.listing(ftp, D):
            if n.startswith("shot_"): v.download(ftp, f"{D}/{n}", out / f"{o.name}_{n}"); shots.append((n[5:-4], out / f"{o.name}_{n}"))
    if shots:
        from PIL import Image, ImageDraw
        shots.sort(key=lambda x: (int(x[0].split("_")[0]), x[0])); c = min(3, len(shots)); s = Image.new("RGB", (c * 640, -(-len(shots) // c) * 377), "navy"); d = ImageDraw.Draw(s)
        for i, (n, f) in enumerate(shots): x, y = i % c * 640, i // c * 377; s.paste(Image.open(f).convert("RGB").resize((640, 363)), (x, y + 14)); d.text((x + 4, y + 1), f"frame {n}", fill="white")
        s.save(out / f"{o.name}.png"); print("screenshots", len(shots))
try: globals()[o.what]()
except VitaError as e: sys.exit(f"error: {e}")
