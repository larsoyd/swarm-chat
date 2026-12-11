#!/usr/bin/env bash
# runs the test suite under wine on a private xvfb with no sound
# with an inno setup installer it also builds swarm.exe and the setup, installs it and tests the installed exe
# usage: test-under-wine.sh WORKDIR PYTHON_INSTALLER [INNO_SETUP_INSTALLER]
# SWARM_TESTS picks test names, for example SWARM_TESTS="TestCli TestWindowLife"
set -uo pipefail

work=${1:?usage: test-under-wine.sh WORKDIR PYTHON_INSTALLER [INNO_SETUP_INSTALLER]}
installer=${2:?python installer .exe required}
inno=${3:-}
repo=$(cd "$(dirname "$0")/../.." && pwd)
mkdir -p "$work"
work=$(cd "$work" && pwd)

for tool in wine wineserver Xvfb timeout; do
    command -v "$tool" >/dev/null || { echo "refused: $tool not installed"; exit 2; }
done
ulimit -c 0
[ "$(ulimit -c)" = 0 ] || { echo "refused: core limit is not 0"; exit 2; }

export WINEPREFIX=$work/prefix WINEDEBUG=-all WINEARCH=win64 KDE_DEBUG=1
export WINEDLLOVERRIDES="winepulse.drv=d;mscoree=d;mshtml=d"
printf 'pcm.!default { type null }\nctl.!default { type hw card 0 }\n' > "$work/asound.conf"
export ALSA_CONFIG_PATH=$work/asound.conf
unset WAYLAND_DISPLAY PULSE_SERVER

exec {fd}<> <(:)
setsid timeout 1800 Xvfb -displayfd "$fd" -screen 0 1024x768x24 -nolisten tcp 2>/dev/null &
xpid=$!
read -r -t 10 -u "$fd" n || { echo "refused: xvfb gave no display"; kill -- -"$xpid"; exit 2; }
export DISPLAY=:$n
cleanup() {
    timeout 30 wineserver -k 2>/dev/null
    kill -- -"$xpid" 2>/dev/null
}
trap cleanup EXIT
echo "[wine] prefix=$WINEPREFIX display=$DISPLAY version=$(timeout 10 wine --version)"

win() { timeout "$1" wine "${@:2}"; }
py='C:\py\python.exe'
setup=$work/setup.log
if [ ! -f "$WINEPREFIX/drive_c/py/python.exe" ]; then
    win 300 wineboot -u >>"$setup" 2>&1 || { echo "[wine] fail step=wineboot log=$setup"; exit 1; }
    win 600 "$installer" /quiet InstallAllUsers=0 Include_launcher=0 Include_test=0 PrependPath=0 'TargetDir=C:\py' \
        >>"$setup" 2>&1 || { echo "[wine] fail step=python-install log=$setup"; exit 1; }
    win 600 "$py" -m pip install --disable-pip-version-check -q pillow==13.0.0 >>"$setup" 2>&1 \
        || { echo "[wine] fail step=pillow log=$setup"; exit 1; }
fi
# wine links Desktop, Documents and friends to the real home, a test prefix gets empty folders instead
for l in "$WINEPREFIX/drive_c/users/$USER"/*; do
    [ -L "$l" ] && rm "$l" && mkdir "$l"
done
win 30 "$py" -c "import sys, tkinter, PIL; print('[wine] python', sys.version.split()[0], 'tk', tkinter.TkVersion, 'pillow', PIL.__version__)" \
    || { echo "[wine] fail step=python-check"; exit 1; }

status=0
t=$SECONDS
read -ra tests <<< "${SWARM_TESTS:-}"
(cd "$repo" && win 900 "$py" test_swarm.py -v "${tests[@]}" 2>&1) | tee "$work/suite.log" | tail -n 40
rc=${PIPESTATUS[0]}
echo "[wine] suite rc=$rc secs=$((SECONDS - t)) log=$work/suite.log"
[ "$rc" = 0 ] || status=1

if [ -n "$inno" ]; then
    t=$SECONDS
    iscc='C:\inno\ISCC.exe'
    if [ ! -f "$WINEPREFIX/drive_c/inno/ISCC.exe" ]; then
        win 300 "$inno" /VERYSILENT /SUPPRESSMSGBOXES /CURRENTUSER '/DIR=C:\inno' >>"$setup" 2>&1 \
            || { echo "[wine] fail step=inno-install log=$setup"; exit 1; }
    fi
    win 300 "$py" -m pip install --disable-pip-version-check -q pyinstaller==6.22.3 >>"$setup" 2>&1 \
        || { echo "[wine] fail step=pyinstaller-install log=$setup"; exit 1; }
    build=$work/build.log
    (cd "$repo" && mkdir -p build && cp swarm build/swarm.py \
        && win 600 "$py" -m PyInstaller --noconfirm --clean --distpath dist --workpath 'build\pyinstaller' \
            'packaging\windows\swarm.spec' && win 300 "$iscc" /Qp /DAppVersion=0.0.0 'packaging\windows\swarm-chat.iss') \
        >"$build" 2>&1 || { echo "[wine] fail step=build log=$build"; exit 1; }
    win 300 "$repo/dist/swarm-chat-0.0.0-setup.exe" /VERYSILENT /SUPPRESSMSGBOXES /NORESTART >>"$setup" 2>&1 \
        || { echo "[wine] fail step=setup log=$setup"; exit 1; }
    home=$(timeout 10 wine cmd /c 'echo %USERPROFILE%' | tr -d '\r')
    exe="$home\\.claude\\skills\\swarm-chat\\swarm.exe"
    unix=$(timeout 10 winepath -u "$exe")
    echo "[wine] built and installed secs=$((SECONDS - t)) files=$(find "$(dirname "$unix")" -type f | wc -l)"
    t=$SECONDS
    (cd "$repo" && SWARM_EXE=$exe win 600 "$py" test_swarm.py -v TestCli TestWindowLife 2>&1) | tee "$work/exe.log" | tail -n 20
    rc=${PIPESTATUS[0]}
    echo "[wine] installed exe suite rc=$rc secs=$((SECONDS - t)) exe=$exe log=$work/exe.log"
    [ "$rc" = 0 ] || status=1
fi
exit $status
