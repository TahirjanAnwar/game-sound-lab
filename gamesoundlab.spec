# PyInstaller recipe for the built Game Sound Lab: one GameSoundLab.exe on Windows, Game Sound Lab.app on macOS.
# Nobody needs Python or FFmpeg to run these (FFmpeg comes inside, from imageio-ffmpeg). GitHub builds them for
# each release (.github/workflows/build.yml).
#
#   Windows:  .venv\Scripts\python.exe -m PyInstaller gamesoundlab.spec --noconfirm    -> dist\GameSoundLab.exe
#   macOS:    tools/build_mac.sh <arm64|x86_64>                                       -> dist-<arch>/*.dmg
import platform
import re
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, copy_metadata

ROOT = Path(SPECPATH)
VERSION = re.search(r'^VERSION = "([^"]+)"', (ROOT / "app.py").read_text(encoding="utf-8"), re.M).group(1)
MAC = sys.platform == "darwin"

datas = [(str(ROOT / "locales" / "*.json"), "locales"),
         (str(ROOT / "assets" / "game_sound_lab.png"), "assets"),
         (str(ROOT / "assets" / "game_sound_lab.ico"), "assets"),
         (str(ROOT / "skill" / "game-sound-list" / "SKILL.md"), "skill/game-sound-list")]
# Gradio serves its web page from files inside the package, and FFmpeg is a file inside imageio-ffmpeg
for package in ("gradio", "gradio_client", "safehttpx", "groovy", "imageio_ffmpeg"):
    datas += collect_data_files(package)
# packages that read their own version number at run time
for package in ("gradio", "gradio_client", "huggingface_hub", "fastapi", "starlette", "uvicorn", "pydantic",
                "pydantic_core", "httpx", "numpy", "pandas", "safehttpx", "groovy", "imageio_ffmpeg", "pywebview",
                "tqdm", "packaging", "filelock", "anyio", "orjson"):
    try:
        datas += copy_metadata(package)
    except Exception:
        pass

a = Analysis([str(ROOT / "app.py")], pathex=[str(ROOT)], datas=datas, hiddenimports=["soundlab"],
             excludes=["tkinter", "matplotlib", "IPython", "torch", "tensorflow", "pytest", "local_engine"],
             module_collection_mode={"gradio": "py", "gradio_client": "py"},  # Gradio reads its own source
             noarchive=False)
pyz = PYZ(a.pure)

if MAC:
    intel = platform.machine() == "x86_64"
    exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="GameSoundLab", console=False, upx=False,
              argv_emulation=False)
    coll = COLLECT(exe, a.binaries, a.datas, upx=False, name="GameSoundLab")
    app = BUNDLE(coll, name="Game Sound Lab.app", icon=str(ROOT / "assets" / "game_sound_lab.png"),
                 bundle_identifier="com.tproduction.gamesoundlab", version=VERSION,
                 info_plist={
                     "CFBundleName": "Game Sound Lab",
                     "CFBundleDisplayName": "Game Sound Lab",
                     "CFBundleShortVersionString": VERSION,
                     "CFBundleVersion": VERSION,
                     "LSMinimumSystemVersion": "10.15" if intel else "12.0",  # Apple Silicon: the FFmpeg inside needs 12
                     "NSHighResolutionCapable": True,
                     "NSHumanReadableCopyright": "© 2026 TahirjanAnwar, MIT License",
                 })
else:
    from PyInstaller.utils.win32.versioninfo import (FixedFileInfo, StringFileInfo, StringStruct, StringTable,
                                                     VarFileInfo, VarStruct, VSVersionInfo)
    numbers = tuple(int(n) for n in VERSION.split(".")) + (0,)
    info = VSVersionInfo(
        ffi=FixedFileInfo(filevers=numbers, prodvers=numbers),
        kids=[StringFileInfo([StringTable("040904B0", [
            StringStruct("CompanyName", "T-production"),
            StringStruct("FileDescription", "Game Sound Lab: sounds and music made for your game"),
            StringStruct("FileVersion", VERSION),
            StringStruct("InternalName", "GameSoundLab"),
            StringStruct("LegalCopyright", "© 2026 TahirjanAnwar, MIT License"),
            StringStruct("OriginalFilename", "GameSoundLab.exe"),
            StringStruct("ProductName", "Game Sound Lab"),
            StringStruct("ProductVersion", VERSION)])]),
            VarFileInfo([VarStruct("Translation", [1033, 1200])])])
    version_file = Path(workpath) / "version_info.txt"
    version_file.parent.mkdir(parents=True, exist_ok=True)
    version_file.write_text(str(info), encoding="utf-8")
    # the one-file exe unpacks for several seconds before Python starts: show a picture meanwhile
    splash = Splash(str(ROOT / "assets" / "splash.png"), binaries=a.binaries, datas=a.datas,
                    text_pos=(230, 262), text_size=10, text_color="#C8C4F0", text_default="Starting...",
                    always_on_top=False)
    exe = EXE(pyz, splash, splash.binaries, a.scripts, a.binaries, a.datas, [], name="GameSoundLab",
              console=False, upx=False, icon=str(ROOT / "assets" / "game_sound_lab.ico"),
              version=str(version_file))
