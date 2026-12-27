"""Build the trophy set of a Butterscotch app: vita/trophies/VERSION.tsv + the game's own icons -> TROPHY.TRP.

python tools/make_trophies.py list VERSION LOG      make the .tsv from a "BS_ACHIEVEMENTS=1" log of tools/bs_run.py (only once: the
                                                    numbers must not change after a release, the Vita stores unlocks by number)
python tools/make_trophies.py build VERSION         -> build/trophies/VERSION/TROPHY.TRP, trophies.txt (for the engine), preview.png

VERSION is 0.9.84 or 1.2. The pack is unsigned: the Vita needs the NoTrpDrm plugin.
"""
import hashlib, io, os, re, struct, subprocess, sys
from pathlib import Path
from xml.sax.saxutils import escape
from PIL import Image
ROOT = Path(__file__).resolve().parent.parent
SETS = {"0.9.84": ("WOHB08400_00", "WORLD OF HORROR", 240), "1.2": ("WOHB12000_00", "WORLD OF HORROR", 188)}  # id, title, x of the icons' column 0
GOLD = {"TRUE DESPAIR", "FINAL STAND III", "FINAL STAND IV", "SHIOKAWA HISTORY VI", "SHIOKAWA HISTORY VII", "PAINTED HOSPITAL", "do something", "RAIN OF SPIDERS", "DUDE", "THE WEATHER'S... FINE?"}
SILVER = re.compile(r"^(Win |Complete |Finish a playthrough|Reach turn|.*(over 90% DOOM|and win$|SOMETHING EVIL|without killing a single))")

def make_list(version, log):
    text = re.sub(r"\n(?!ACHIEVEMENT\t)(?=[^\n]*\t)", "#", Path(log).read_text("utf8", "replace").replace("\r", ""))  # a "#" in a name became a line break
    found = {}
    for line in text.split("\n"):
        if line.startswith("ACHIEVEMENT\t"):
            row, col, _, name, detail = line.split("\t")[1:6]
            name = name.strip().rstrip(","); detail = detail.strip().rstrip(",").replace("_other_", "other").replace("\u2019", "'")
            found[int(row), int(col)] = (name.replace("\u2019", "'"), detail[0].upper() + detail[1:])
    out = ["0\t-\t-\tP\tWORLD OF HORROR\tEarn every other trophy"]
    for number, (key, (name, detail)) in enumerate(sorted(found.items()), 1):
        out.append(f"{number}\t{key[0]}\t{key[1]}\t{'G' if name in GOLD else 'S' if SILVER.match(detail) else 'B'}\t{name}\t{detail}")
    path = ROOT / f"vita/trophies/{version}.tsv"
    if path.exists(): sys.exit(f"{path} exists; its numbers must not change")
    path.write_text("\n".join(out) + "\n", "utf8", newline="\n"); print(len(found), "achievements ->", path)

def icon_sheet(version, work):
    sheet = work / "s_menu_new_6.png"
    if not sheet.exists():
        script = work / "export.csx"
        script.write_text('using System.IO; using UndertaleModLib.Util;\nusing (var w = new TextureWorker()) w.ExportAsPNG(Data.Sprites.ByName("s_menu_new").Textures[6].Texture, Environment.GetEnvironmentVariable("SHEET_OUT"), null, true);\n')
        subprocess.run([str(ROOT / ".tooling/undertale-mod-cli-0.9.2.0/UndertaleModCli.exe"), "load", str(ROOT / f"asset_swap/woh {version}/data.win"), "-s", str(script)],
                       env={**os.environ, "SHEET_OUT": str(sheet)}, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, check=True)
    return Image.open(sheet).convert("RGBA")

def png(image):
    f = io.BytesIO(); image.convert("RGBA").save(f, "PNG", optimize=True); return f.getvalue()

def pack(files):
    table = b""; body = b""; at = 64 + 64 * len(files)
    for name, data in files:
        table += struct.pack(">32sQQI12s", name.encode(), at + len(body), len(data), 0, bytes(12)); body += data + bytes(-len(data) % 16)
    head = lambda sha: struct.pack(">IIQIII20s16s", 0xDCA24D00, 2, at + len(body), len(files), 64, 0, sha, bytes(16))
    return head(hashlib.sha1(head(bytes(20)) + table + body).digest()) + table + body

def build(version):
    comm, title, left = SETS[version]; work = ROOT / f"build/trophies/{version}"; work.mkdir(parents=True, exist_ok=True)
    rows = [l.split("\t") for l in (ROOT / f"vita/trophies/{version}.tsv").read_text("utf8").splitlines()]
    assert [int(r[0]) for r in rows] == list(range(len(rows))) and len(rows) <= 128 and rows[0][3] == "P" and all(len(r) == 6 for r in rows)
    assert all(len(r[4].encode()) < 128 and len(r[5].encode()) < 1024 for r in rows)
    def xml(texts):
        o = ["<!--Sce-Np-Trophy-Signature: " + "x" * 320 + "-->", '<trophyconf version="1.1" platform="psp2" policy="large">', f" <npcommid>{comm}</npcommid>",
             " <trophyset-version>01.00</trophyset-version>", ' <parental-level license-area="default">0</parental-level>']
        if texts: o += [f" <title-name>{escape(title)}</title-name>", f" <title-detail>Trophies for {escape(title)}</title-detail>"]
        for number, _, _, grade, name, detail in rows:
            tag = f' <trophy id="{int(number):03d}" hidden="no" ttype="{grade}" pid="{"-1" if grade == "P" else "000"}"'
            o += [tag + ">", f"  <name>{escape(name)}</name>", f"  <detail>{escape(detail)}</detail>", " </trophy>"] if texts else [tag + "/>"]
        return ("\n".join(o + ["</trophyconf>"]) + "\n").encode("utf8")
    banner = Image.new("RGB", (320, 176)); banner.paste(Image.open(ROOT / "vita/livearea/startup.png").convert("RGB"), (20, 9))
    icons = [Image.open(ROOT / "vita/livearea/icon0.png").convert("RGB").resize((240, 240), Image.LANCZOS)]
    sheet = icon_sheet(version, work)
    for _, row, col, *_ in rows[1:]:
        x = left + 26 * int(col); y = 22 + 26 * (int(row) - 1); cell = sheet.crop((x - 1, y - 1, x + 22, y + 22)); assert cell.getextrema()[3] == (255, 255), (row, col)
        icon = Image.new("RGB", (240, 240)); icon.paste(cell.convert("RGB").resize((230, 230), Image.NEAREST), (5, 5)); icons.append(icon)
    trp = pack([("TROPCONF.SFM", xml(False)), ("TROP.SFM", xml(True)), ("ICON0.PNG", png(banner))] + [(f"TROP{i:03d}.PNG", png(icon)) for i, icon in enumerate(icons)])
    (work / "TROPHY.TRP").write_bytes(trp)
    (work / "trophies.txt").write_text(comm + "\n" + "".join(f"{r[0]} {r[1]} {r[2]}\n" for r in rows[1:]), newline="\n")
    look = Image.new("RGB", (12 * 84, -(-len(icons) // 12) * 84), "navy")
    for i, icon in enumerate(icons): look.paste(icon.resize((80, 80)), (i % 12 * 84, i // 12 * 84))
    look.save(work / "preview.png"); grades = "".join(r[3] for r in rows)
    print(version, comm, len(rows), "trophies", {g: grades.count(g) for g in "PGSB"}, len(trp) // 1024, "KB")

if __name__ == "__main__":
    if sys.argv[1] == "list": make_list(sys.argv[2], sys.argv[3])
    else: build(sys.argv[2])
