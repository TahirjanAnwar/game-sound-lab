#!/bin/bash
# Builds Game Sound Lab.app and the .dmg on a Mac, with Python 3.11 from python.org (Intel and Apple Silicon).
#   bash tools/build_mac.sh arm64    -> dist-arm64/GameSoundLab-mac-AppleSilicon.dmg   (macOS 12 and newer)
#   bash tools/build_mac.sh x86_64   -> dist-x86_64/GameSoundLab-mac-Intel.dmg         (macOS 10.15 and newer)
# On an Apple Silicon Mac the Intel build runs under Rosetta. GitHub runs this for every release.
set -euo pipefail
cd "$(dirname "$0")/.."
ARCH="${1:-$(uname -m)}"
PYTHON="${PYTHON:-/Library/Frameworks/Python.framework/Versions/3.11/bin/python3.11}"
case "$ARCH" in
  arm64)  NAME=AppleSilicon; MINOS=12.0;  PLATFORM=macosx_12_0_arm64 ;;   # the FFmpeg inside needs macOS 12
  x86_64) NAME=Intel;        MINOS=10.15; PLATFORM=macosx_10_15_x86_64 ;;
  *) echo "Give arm64 or x86_64"; exit 1 ;;
esac
run() { arch -"$ARCH" "$@"; }

VENV="venv-$ARCH"
rm -rf "$VENV" "build-$ARCH" "dist-$ARCH" "wheels-$ARCH"
run "$PYTHON" -m venv "$VENV"
run "$VENV/bin/python" -m pip install --quiet --upgrade pip
run "$VENV/bin/python" -m pip install --quiet -r requirements-mac.txt

# pip takes the newest wheels the BUILD Mac can run (numpy's arm64 wheel for macOS 14+, for example). Swap in the
# wheels made for the oldest macOS we support, for every package that has one.
echo "== wheels for macOS $MINOS"
run "$VENV/bin/python" -m pip freeze --exclude-editable | grep -v '^-e' > "build-requirements-$ARCH.txt" || true
mkdir -p "wheels-$ARCH"
while read -r requirement; do
  run "$VENV/bin/python" -m pip download --quiet --no-deps --only-binary=:all: --platform "$PLATFORM" \
    --python-version 3.11 --implementation cp -d "wheels-$ARCH" "$requirement" 2>/dev/null || true
done < "build-requirements-$ARCH.txt"
if ls "wheels-$ARCH"/*.whl >/dev/null 2>&1; then
  run "$VENV/bin/python" -m pip install --quiet --force-reinstall --no-deps "wheels-$ARCH"/*.whl
fi

echo "== build"
export MACOSX_DEPLOYMENT_TARGET="$MINOS"
run "$VENV/bin/python" -m PyInstaller gamesoundlab.spec --noconfirm --distpath "dist-$ARCH" --workpath "build-$ARCH"
APP="dist-$ARCH/Game Sound Lab.app"
codesign --force --deep --sign - "$APP"      # ad-hoc: Apple Silicon only runs signed code
run "$VENV/bin/python" tools/mac_min_version.py "$APP" "$ARCH" "$MINOS"

echo "== self-test of the built app (sound engine with its own FFmpeg, and the window's server)"
REPORT="$PWD/build-$ARCH/self-test.txt"
export GAME_SOUND_LAB_HOME="$PWD/build-$ARCH/home"
run "$APP/Contents/MacOS/GameSoundLab" --self-test "$REPORT" || { cat "$REPORT" 2>/dev/null; echo "SELF-TEST FAILED"; exit 1; }
cat "$REPORT"

echo "== dmg"
STAGE="build-$ARCH/dmg"
rm -rf "$STAGE" && mkdir -p "$STAGE"
cp -R "$APP" "$STAGE/"
ln -s /Applications "$STAGE/Applications"
DMG="dist-$ARCH/GameSoundLab-mac-$NAME.dmg"
for attempt in 1 2 3; do   # hdiutil sometimes reports "Resource busy" on GitHub's Macs
  if hdiutil create -volname "Game Sound Lab" -srcfolder "$STAGE" -ov -format UDZO "$DMG"; then break; fi
  [ "$attempt" = 3 ] && exit 1
  sleep 15
done
ls -lh "$DMG"
