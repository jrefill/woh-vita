"""Copy the cursor and settings code of the YoYo Loader build into a script for the Butterscotch build.

python tools/vita_shared_csx.py OUTPUT.csx
Both builds then share one source: tools/utmt_prepare_loopcat_vita.csx.
"""
import sys
from pathlib import Path
BLOCKS = (
    ("// Left stick moves the cursor and the D-pad jumps", "// Story text was wrapped again every frame"),
    ("// Settings. Both pages took each button's box", "// Battle intro. The two curtains moved"),
)


def shared_script(source: str) -> str:
    parts = []
    for first, after in BLOCKS:
        if source.count(first) != 1 or source.count(after) != 1 or source.index(first) > source.index(after):
            raise ValueError(f"block not found: {first}")
        parts.append(source[source.index(first):source.index(after)])
    return ("// Made by tools/vita_shared_csx.py from utmt_prepare_loopcat_vita.csx.\nusing UndertaleModLib.Compiler;\n\n"
            "CodeImportGroup imports = new(Data) { ThrowOnNoOpFindReplace = true };\n\n" + "".join(parts) + "imports.Import();\n")


if __name__ == "__main__":
    source = Path(__file__).resolve().parent / "utmt_prepare_loopcat_vita.csx"
    Path(sys.argv[1]).write_text(shared_script(source.read_text("utf-8")), "utf-8")
