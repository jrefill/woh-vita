#!/bin/sh
# "sh tools/build_butterscotch_vita.sh 12" makes the 1.2 app, with its own title and data folder.
# Incremental Vita build of .tooling/butterscotch -> .tooling/butterscotch/build-vita/Butterscotch.vpk; prints only problems.
cd "$(dirname "$0")/../.tooling" || exit 1
export VITASDK="$(cygpath -m "$PWD/vitasdk-softfp")"; export PATH="$VITASDK/bin:$PATH"
NINJA="$(ls "/c/Program Files"*/"Microsoft Visual Studio"/2022/*/Common7/IDE/CommonExtensions/Microsoft/CMake/Ninja/ninja.exe | head -1)"
B=butterscotch/build-vita; L=butterscotch/build-vita.log; OUT=butterscotch-vita/WOH-Butterscotch.vpk
I=WOHBS0984
[ "$1" = 12 ] && { B=butterscotch/build-vita12; L=butterscotch/build-vita12.log; OUT=butterscotch-vita12/WOH-Butterscotch-1.2.vpk; I=WOHBS1200; set -- -DVITA_DATA_DIR=ux0:data/wohbs12; }
V=0.9.84; N=WOHB08400_00; [ "$OUT" = butterscotch-vita/WOH-Butterscotch.vpk ] || { V=1.2; N=WOHB12000_00; }
(cd .. && PYTHONPATH="$(cygpath -m "$PWD/.tooling/python")" PYTHONUTF8=1 python tools/make_trophies.py build $V) || exit 1
R="$(cygpath -m "$PWD/../build/trophies/$V")"; TR="$R/TROPHY.TRP;sce_sys/trophy/$N/TROPHY.TRP;$R/trophies.txt;trophies.txt;$(cygpath -m "$PWD/../licenses/APP-LICENSES.txt");licenses.txt"
A="$(cygpath -m "$PWD/../vita/livearea")"; T="$(cygpath -m "$PWD/../vita/livearea-template.xml")"; C=sce_sys/livearea/contents
cmake-4.4.4-windows-x86_64/bin/cmake.exe -G Ninja -DCMAKE_MAKE_PROGRAM="$(cygpath -m "$NINJA")" "$@" "-DVITA_APP_NAME=WORLD OF HORROR" -DVITA_TITLEID=$I -DPLATFORM=vita -DCMAKE_BUILD_TYPE=Release "-DVITA_LIVEAREA=$A/icon0.png;sce_sys/icon0.png;$A/bg.png;$C/bg.png;$A/startup.png;$C/startup.png;$T;$C/template.xml;$TR" -S butterscotch -B $B > $L 2>&1 || { tail -30 $L; exit 1; }
"$NINJA" -C $B > $L 2>&1; r=$?
{ grep -oE "undefined reference to .*" $L; grep -E " error:|FAILED" $L; } | sort | uniq -c | cut -c1-200 | head -40
[ $r = 0 ] && cp $B/Butterscotch.vpk ../build/$OUT
echo "build exit $r"; exit $r
