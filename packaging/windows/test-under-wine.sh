#!/usr/bin/env bash
# runs the test suite under wine on a private xvfb with no sound
# optionally test a Windows Qt installer built by CI
# usage: test-under-wine.sh WORKDIR PYTHON_INSTALLER [SWARM_SETUP_EXE]
# SWARM_TESTS picks test names, for example SWARM_TESTS="TestCli TestWindowLife"
set -uo pipefail

work=${1:?usage: test-under-wine.sh WORKDIR PYTHON_INSTALLER [SWARM_SETUP_EXE]}
installer=${2:?python installer .exe required}
bundle=${3:-}
repo=$(cd "$(dirname "$0")/../.." && pwd)
mkdir -p "$work"
work=$(cd "$work" && pwd)

for tool in wine winepath Xvfb xdpyinfo timeout; do
    command -v "$tool" >/dev/null || { echo "refused: $tool not installed"; exit 2; }
done
ulimit -c 0
[ "$(ulimit -c)" = 0 ] || { echo "refused: core limit is not 0"; exit 2; }

export WINEPREFIX=$work/prefix WINEDEBUG=-all WINEARCH=win64 KDE_DEBUG=1
export WINEDLLOVERRIDES="winepulse.drv=d;mscoree=d;mshtml=d"
printf 'pcm.!default { type null }\nctl.!default { type hw card 0 }\n' > "$work/asound.conf"
export ALSA_CONFIG_PATH=$work/asound.conf
unset DISPLAY WAYLAND_DISPLAY PULSE_SERVER

exec {fd}<> <(:)
setsid timeout 1800 Xvfb -displayfd "$fd" -screen 0 1024x768x24 -nolisten tcp 2>/dev/null &
xpid=$!
cleanup() {
    local group
    group=$(ps -o pid,pgid,args -g "$xpid") || return
    printf '%s\n' "$group"
    if awk -v id="$xpid" '
        NR > 1 && ($2 != id || $3 !~ /^(timeout|Xvfb)$/ || !/Xvfb -displayfd /) {bad=1}
        END {exit bad || NR < 2}' <<< "$group"; then
        kill -- -"$xpid"
    fi
}
trap cleanup EXIT
read -r -t 10 -u "$fd" n || { echo "refused: xvfb gave no display"; exit 2; }
export DISPLAY=:$n
echo "[wine] prefix=$WINEPREFIX display=$DISPLAY version=$(timeout 10 wine --version)"

win() {
    timeout 5 xdpyinfo >/dev/null || return 2
    timeout "$1" wine "${@:2}"
}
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

if [ -n "$bundle" ]; then
    t=$SECONDS
    win 300 "$bundle" --confirm-command --default-answer install >>"$setup" 2>&1 \
        || { echo "[wine] fail step=setup log=$setup"; exit 1; }
    home=$(timeout 10 wine cmd /c 'echo %USERPROFILE%' | tr -d '\r')
    exe="$home\\.claude\\skills\\swarm-chat\\swarm.exe"
    unix=$(timeout 10 winepath -u "$exe") || exit 1
    [[ "$unix" == "$WINEPREFIX"/drive_c/users/* && -f "$unix" ]] || exit 1
    echo "[wine] installed secs=$((SECONDS - t)) files=$(find "$(dirname "$unix")" -type f | wc -l)"
    t=$SECONDS
    (cd "$repo" && SWARM_EXE=$exe win 600 "$py" test_swarm.py -v TestCli TestWindowLife 2>&1) | tee "$work/exe.log" | tail -n 20
    rc=${PIPESTATUS[0]}
    echo "[wine] installed exe suite rc=$rc secs=$((SECONDS - t)) exe=$exe log=$work/exe.log"
    [ "$rc" = 0 ] || status=1
    win 180 "$(dirname "$unix")/maintenancetool.exe" --confirm-command --default-answer purge >>"$setup" 2>&1 \
        || { echo "[wine] fail step=purge log=$setup"; exit 1; }
fi
exit $status
