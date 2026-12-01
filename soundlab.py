r"""
Game Sound Lab engine: turn a game's sound list into game-ready sounds.

One folder per game in Documents\Game Sound Lab\projects\<game>\ (the same place for the exe, the Mac app,
the source version and Claude Code's skill):
  soundlist.json  every sound the game needs (written by Claude Code's game-sound-list skill)
  made.json       versions made so far, which one is picked, what it cost (written by this tool)
  raw\            files exactly as KIE (Suno) or the synth made them
  clean\          game-ready copies (.ogg): silence cut, loudness set, loops joined smoothly
  final\          the picked version of each sound, ready to upload to Roblox

How sounds are made (the mode, chosen in the app, with "soundlab.cmd mode", or --mode):
  paid   KIE (Suno Sounds / Suno music): best quality, costs credits
  free   built-in synth for menu sounds + free CC0 sounds found on Freesound.org (free API key)
  local  Stable Audio Open on this PC's NVIDIA GPU (run setup-local.cmd once): free per sound

Command line (soundlab.cmd runs this file with the app's Python):
  soundlab.cmd projects                          list the games
  soundlab.cmd mode [paid|free|local]            show or change the mode
  soundlab.cmd local-check                       is the Local engine installed and ready?
  soundlab.cmd validate <game>                   check a sound list
  soundlab.cmd status <game>                     what is made and picked
  soundlab.cmd cost <game> [--ids A,B] [--priority must] [--remake]
  soundlab.cmd make <game> --ids A,B [--yes]     make sounds (costs KIE credits; asks first without --yes)
  soundlab.cmd collect <game>                    fetch sounds KIE finished after a time-out
  soundlab.cmd clean <game> [--ids A,B]          clean the made versions again
  soundlab.cmd import <game> <ID> <file>         add your own audio file as a new version
  soundlab.cmd pick <game> <ID> <version>        pick the version to keep
  soundlab.cmd export <game>                     copy the picked sounds to final\
  soundlab.cmd roblox <game>                     what to upload to Roblox, and how far adding to the game is
  soundlab.cmd balance                           KIE credits left

Adding the picked sounds to the Roblox game is done by Claude Code through Roblox Studio (skill
game-sound-list): it reads roblox-plan.json (written by "roblox" or the app's Add to game button) and writes
one line per step to roblox-log.txt, which the app shows as progress.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

import numpy as np

APP_NAME = "Game Sound Lab"
FROZEN = bool(getattr(sys, "frozen", False))  # the built GameSoundLab.exe / Game Sound Lab.app
ROOT = Path(sys.executable).resolve().parent if FROZEN else Path(__file__).resolve().parent
RESOURCES = Path(getattr(sys, "_MEIPASS", ROOT))  # texts, pictures and the skill (inside the build when frozen)


def documents_dir() -> Path:
    """The user's Documents folder (Windows asks the system, so a OneDrive-moved Documents is found too)."""
    if sys.platform == "win32":
        try:
            import ctypes
            from ctypes import wintypes

            class GUID(ctypes.Structure):
                _fields_ = [("Data1", wintypes.DWORD), ("Data2", wintypes.WORD), ("Data3", wintypes.WORD),
                            ("Data4", wintypes.BYTE * 8)]
            docs = GUID(0xFDD39AD0, 0x238F, 0x46AF, (wintypes.BYTE * 8)(0xAD, 0xB4, 0x6C, 0x85, 0x48, 0x03, 0x69, 0xC7))
            ptr = ctypes.c_wchar_p()
            if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(docs), 0, None, ctypes.byref(ptr)) == 0:
                path = Path(ptr.value)
                ctypes.windll.ole32.CoTaskMemFree(ptr)
                return path
        except Exception:
            pass
    return Path.home() / "Documents"


def settings_dir() -> Path:
    """Settings and keys: next to the code for a source copy, the system's app-data folder for the built app."""
    if not FROZEN:
        return ROOT
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / APP_NAME
    return Path(os.environ.get("APPDATA") or Path.home()) / APP_NAME


# Every copy of the app (exe, Mac app, source) and Claude Code's skill share one place for the games
DATA_DIR = Path(os.environ.get("GAME_SOUND_LAB_HOME") or documents_dir() / APP_NAME)
PROJECTS_DIR = DATA_DIR / "projects"
SETTINGS_FILE = settings_dir() / "settings.json"
FORMAT = "game-sound-lab/1"
SAMPLE_RATE = 48000  # Roblox accepts up to 48 kHz
KIE_BASE = "https://api.kie.ai"
USD_PER_CREDIT = 0.005  # KIE price list on 30 Nov 2026: 12 credits = $0.06

# How each kind of sound is made. One KIE request gives two versions.
ENGINES = {
    "suno-sounds": {"model": "ai-music-api/sounds", "credits": 2.5, "kie": True},
    "suno-music": {"model": "ai-music-api/generate", "credits": 12.0, "kie": True},
    "synth": {"credits": 0.0, "kie": False},  # small built-in synth for menu sounds, free
    "freesound": {"credits": 0.0, "kie": False},  # free CC0 sounds from Freesound.org (Free mode)
    "local": {"credits": 0.0, "kie": False},  # Stable Audio Open on this PC's GPU (Local mode)
}
MODES = ("paid", "free", "local")
FREESOUND_API = "https://freesound.org/apiv2"
FREESOUND_SECONDS = {"sfx": (0, 4), "sting": (1, 10), "loop": (3, 90), "music": (15, 240)}  # search range per kind
LOCAL_PYTHON = ROOT / ".venv-local" / "Scripts" / "python.exe"  # made by setup-local.cmd
LOCAL_WORKER = ROOT / "local_engine.py"
LOCAL_SECONDS = {"sfx": 2.0, "sting": 5.0, "loop": 12.0, "music": 45.0}  # default lengths to ask for
LOCAL_MAX_SECONDS = 47.0  # Stable Audio Open makes up to 47 s
NOTHING_TO_MAKE = ("reuse", "keep", "effect", "voice")  # sound already exists, or is made another way
PRIORITIES = ("must", "should", "nice")
STATUSES = ("new", "replace", "reuse", "keep")
KINDS = ("sfx", "sting", "loop", "music")
SOUND_KEYS = ("Any", "Cm", "C#m", "Dm", "D#m", "Em", "Fm", "F#m", "Gm", "G#m", "Am", "A#m", "Bm",
              "C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")
SYNTH_PRESETS = ("click", "beep", "ding", "chime", "error", "sparkle", "whoosh-up", "whoosh-down")

# Game-ready targets. Effects are mono so Roblox can place them in 3D; peaks stay under -1 dB so
# nothing distorts; loops get a 1-second crossfade so the end flows into the start.
CLEAN = {
    "sfx": {"channels": 1, "peak_db": -1.5, "keep_end": 0.06, "fade_out": 0.04},
    "sting": {"channels": 2, "peak_db": -1.5, "keep_end": 0.15, "fade_out": 0.08},
    "loop": {"channels": 2, "lufs": -24.0, "true_peak": -2.0, "crossfade": 1.0},
    "music": {"channels": 2, "lufs": -18.0, "true_peak": -1.5, "keep_end": 0.2, "fade_out": 0.05},
}
SILENCE_DB = -50.0


class SoundLabError(Exception):
    """A problem the user can understand and fix."""


# ---------------------------------------------------------------------------------------------
# Settings and small helpers
# ---------------------------------------------------------------------------------------------

def load_settings() -> dict:
    try:
        return json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_setting(key: str, value) -> None:
    settings = load_settings()
    settings[key] = value
    SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
    SETTINGS_FILE.write_text(json.dumps(settings, indent=2, ensure_ascii=False), encoding="utf-8")


def kie_key() -> str:
    return (os.environ.get("KIE_API_KEY") or load_settings().get("kie_api_key") or "").strip()


def freesound_key() -> str:
    return (os.environ.get("FREESOUND_API_KEY") or load_settings().get("freesound_api_key") or "").strip()


def current_mode() -> str:
    mode = load_settings().get("mode")
    if mode in MODES:
        return mode
    return "paid" if kie_key() else "free"


def usd(credits: float) -> str:
    return f"{credits * USD_PER_CREDIT:.2f}"


def now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-") or "game"


def safe_filename(text: str) -> str:
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "", text).strip(" .")[:90] or "sound"


def tool(name: str = "ffmpeg") -> str:
    """FFmpeg: the copy inside the app (imageio-ffmpeg), else one installed on this PC."""
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        path = shutil.which(name)
        if path:
            return path
    raise SoundLabError("FFmpeg was not found. Install it (winget install Gyan.FFmpeg) and restart.")


def preview_file(path: Path) -> Path:
    """A file the window can play. Macs before Sonoma can't play .ogg, so they get a .wav copy (made once)."""
    path = Path(path)
    if sys.platform != "darwin" or path.suffix.lower() != ".ogg":
        return path
    wav = path.parent / "_preview" / (path.stem + ".wav")
    if not wav.is_file() or wav.stat().st_mtime < path.stat().st_mtime:
        wav.parent.mkdir(exist_ok=True)
        run_ffmpeg(["-v", "error", "-y", "-i", str(path), "-c:a", "pcm_s16le", str(wav)], what=path.name)
    return wav


# ---------------------------------------------------------------------------------------------
# Games (projects) and their sound lists
# ---------------------------------------------------------------------------------------------

def list_projects() -> list[str]:
    if not PROJECTS_DIR.is_dir():
        return []
    return sorted(p.name for p in PROJECTS_DIR.iterdir() if (p / "soundlist.json").is_file())


def project_dir(project: str) -> Path:
    folder = PROJECTS_DIR / (project or "")
    if not project or not (folder / "soundlist.json").is_file():
        raise SoundLabError(f"There is no sound list for '{project}' (expected {folder / 'soundlist.json'}).")
    return folder


def load_list(project: str, strict: bool = True) -> dict:
    path = project_dir(project) / "soundlist.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as exc:
        raise SoundLabError(f"{path.name} is not valid JSON: {exc}") from exc
    if strict:
        problems = validate(data)
        if problems:
            raise SoundLabError("The sound list has problems:\n- " + "\n- ".join(problems[:15]))
    return data


def save_list(project: str, data: dict) -> None:
    path = project_dir(project) / "soundlist.json"
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def validate(data: dict) -> list[str]:
    """Everything wrong with a sound list, in plain words (empty list = fine)."""
    problems = []
    if not isinstance(data, dict):
        return ["the file must hold one JSON object"]
    if data.get("format") != FORMAT:
        problems.append(f'"format" must be "{FORMAT}"')
    sounds = data.get("sounds")
    if not isinstance(sounds, list) or not sounds:
        return problems + ['"sounds" must be a list with at least one sound']
    seen = set()
    for i, s in enumerate(sounds):
        if not isinstance(s, dict):
            problems.append(f"sounds[{i}] is not an object")
            continue
        sid = str(s.get("id") or "")
        where = sid or f"sounds[{i}]"
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,40}", sid):
            problems.append(f"{where}: id must be letters, digits, - or _ (no spaces)")
        elif sid in seen:
            problems.append(f"{sid}: this id is used twice")
        seen.add(sid)
        for field in ("name", "engine", "priority", "status"):
            if not s.get(field):
                problems.append(f"{where}: {field} is missing")
        engine = s.get("engine")
        if engine and engine not in ENGINES and engine not in NOTHING_TO_MAKE:
            problems.append(f"{where}: unknown engine '{engine}'")
        if s.get("priority") and s["priority"] not in PRIORITIES:
            problems.append(f"{where}: priority must be one of {', '.join(PRIORITIES)}")
        if s.get("status") and s["status"] not in STATUSES:
            problems.append(f"{where}: status must be one of {', '.join(STATUSES)}")
        if s.get("kind") and s["kind"] not in KINDS:
            problems.append(f"{where}: kind must be one of {', '.join(KINDS)}")
        prompt = s.get("prompt") or ""
        if engine in ("suno-sounds", "suno-music") and not prompt.strip():
            problems.append(f"{where}: prompt is missing")
        if engine == "suno-sounds" and len(prompt) > 500:
            problems.append(f"{where}: prompt is {len(prompt)} characters (Suno Sounds takes 500)")
        if engine == "suno-music" and len(prompt) > 1000:
            problems.append(f"{where}: prompt is {len(prompt)} characters (Suno music takes 1000)")
        if engine == "synth" and s.get("synth") not in SYNTH_PRESETS:
            problems.append(f"{where}: synth must be one of {', '.join(SYNTH_PRESETS)}")
        if s.get("key") and s["key"] not in SOUND_KEYS:
            problems.append(f"{where}: key must be one of {', '.join(SOUND_KEYS)}")
        if s.get("bpm") not in (None, ""):
            try:
                if not 1 <= int(s["bpm"]) <= 300:
                    raise ValueError
            except (TypeError, ValueError):
                problems.append(f"{where}: bpm must be a number from 1 to 300")
        if s.get("seconds") not in (None, ""):
            try:
                if float(s["seconds"]) <= 0:
                    raise ValueError
            except (TypeError, ValueError):
                problems.append(f"{where}: seconds must be a positive number")
    return problems


def kind_of(sound: dict) -> str:
    if sound.get("kind") in KINDS:
        return sound["kind"]
    if sound.get("engine") == "suno-music":
        return "music"
    return "loop" if sound.get("loop") else "sfx"


def makeable(sound: dict) -> bool:
    """True when this tool can make the sound (not reuse/keep, not voice or a Roblox effect)."""
    return sound.get("engine") in ENGINES and sound.get("status") in ("new", "replace")


def engine_for(sound: dict, mode: str | None = None) -> str | None:
    """The engine that makes this sound in a mode (None = nothing to make). The list names the paid
    engine; Free mode finds a CC0 sound instead and Local mode makes it on the GPU. Synth stays synth."""
    if not makeable(sound):
        return None
    engine = sound["engine"]
    if engine in ("synth", "freesound", "local"):
        return engine
    return {"paid": engine, "free": "freesound", "local": "local"}.get(mode or current_mode(), engine)


def target_seconds(sound: dict) -> float:
    """Length to ask for: 'seconds', else the first number in 'length', else a default for the kind."""
    value = sound.get("seconds")
    if value in (None, ""):
        m = re.search(r"\d+(?:\.\d+)?", str(sound.get("length") or ""))
        value = float(m.group(0)) if m else LOCAL_SECONDS[kind_of(sound)]
    return float(value)


def search_words(sound: dict) -> str:
    """Words for a Freesound search: the list's 'search' field, else the sound's name."""
    words = sound.get("search") or re.sub(r"\(.*?\)", " ", sound.get("name") or "")
    return " ".join(re.findall(r"[A-Za-z0-9']+", words))[:80] or str(sound.get("id", ""))


def sections(data: dict) -> list[tuple[str, str]]:
    """(id, name) of the parts of the list, in order."""
    named = [(str(x.get("id")), str(x.get("name") or x.get("id"))) for x in data.get("sections") or []
             if isinstance(x, dict) and x.get("id")]
    known = {sid for sid, _ in named}
    for s in data.get("sounds", []):
        sec = s.get("section") or "other"
        if sec not in known:
            named.append((sec, sec.capitalize()))
            known.add(sec)
    return named


# ---------------------------------------------------------------------------------------------
# What has been made (made.json)
# ---------------------------------------------------------------------------------------------

def load_made(project: str) -> dict:
    path = project_dir(project) / "made.json"
    try:
        made = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        made = {}
    made.setdefault("sounds", {})
    made.setdefault("pending", {})
    made.setdefault("spent_credits", 0.0)
    return made


def save_made(project: str, made: dict) -> None:
    path = project_dir(project) / "made.json"
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(made, indent=1, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def versions_of(made: dict, sid: str) -> list[dict]:
    return (made["sounds"].get(sid) or {}).get("versions") or []


def picked_of(made: dict, sid: str):
    return (made["sounds"].get(sid) or {}).get("picked")


def next_version(project: str, made: dict, sid: str) -> int:
    folder = project_dir(project)
    n = max([v["n"] for v in versions_of(made, sid)] + [0]) + 1

    def taken(number: int) -> bool:
        return any(next((folder / sub).glob(f"{sid}_v{number}.*"), None) is not None for sub in ("raw", "clean"))
    while taken(n):
        n += 1  # never overwrite a file, even one made.json doesn't know about
    return n


def store_version(project: str, sound: dict, write_raw, suffix: str, engine: str,
                  credits: float = 0.0, task: str | None = None, extra: dict | None = None) -> dict:
    """Save a new version: write_raw(path) writes the raw file, then it is cleaned and checked."""
    folder = project_dir(project)
    sid = sound["id"]
    n = next_version(project, load_made(project), sid)
    (folder / "raw").mkdir(exist_ok=True)
    (folder / "clean").mkdir(exist_ok=True)
    raw = folder / "raw" / f"{sid}_v{n}{suffix.lower()}"
    write_raw(raw)
    clean = folder / "clean" / f"{sid}_v{n}.ogg"
    kind = kind_of(sound)
    clean_file(raw, clean, kind)
    version = {"n": n, "raw": raw.relative_to(folder).as_posix(), "clean": clean.relative_to(folder).as_posix(),
               "engine": engine, "credits": round(credits, 3), "task": task, "made": now(),
               "check": check_file(clean, kind), **(extra or {})}
    made = load_made(project)
    made["sounds"].setdefault(sid, {"versions": [], "picked": None})["versions"].append(version)
    save_made(project, made)
    return version


def pick(project: str, sid: str, n: int | None) -> None:
    made = load_made(project)
    if n is not None and not any(v["n"] == int(n) for v in versions_of(made, sid)):
        raise SoundLabError(f"{sid} has no version {n}.")
    made["sounds"].setdefault(sid, {"versions": [], "picked": None})["picked"] = None if n is None else int(n)
    save_made(project, made)


def status_rows(project: str) -> list[dict]:
    data = load_list(project, strict=False)
    made = load_made(project)
    rows = []
    for s in data.get("sounds", []):
        sid = s.get("id")
        versions = versions_of(made, sid)
        rows.append({
            "id": sid, "name": s.get("name", ""), "section": s.get("section") or "other",
            "priority": s.get("priority", ""), "status": s.get("status", ""), "engine": s.get("engine", ""),
            "kind": kind_of(s), "versions": len(versions), "picked": picked_of(made, sid),
            "pending": sid in made["pending"], "makeable": makeable(s),
            "credits": ENGINES.get(s.get("engine"), {}).get("credits", 0.0),
        })
    return rows


def estimate(sounds: list[dict], mode: str | None = None) -> dict:
    mode = mode or current_mode()
    engines = [e for e in (engine_for(s, mode) for s in sounds) if e]
    paid = [e for e in engines if ENGINES[e]["kie"]]
    credits = sum(ENGINES[e]["credits"] for e in paid)
    return {"kie": len(paid), "free": len(engines) - len(paid), "count": len(engines), "credits": credits,
            "usd": usd(credits), "mode": mode}


def select(project: str, ids: list[str] | None = None, priority: str | None = None,
           remake: bool = False) -> list[dict]:
    """Sounds to make: makeable ones, filtered by id or priority, and (unless remake) not made yet."""
    data = load_list(project)
    made = load_made(project)
    by_id = {s["id"]: s for s in data["sounds"]}
    if ids:
        missing = [i for i in ids if i not in by_id]
        if missing:
            raise SoundLabError("Not in the sound list: " + ", ".join(missing))
        chosen = [by_id[i] for i in dict.fromkeys(ids)]
    else:
        chosen = list(data["sounds"])
    chosen = [s for s in chosen if makeable(s) and (not priority or s.get("priority") == priority)]
    if not remake:
        chosen = [s for s in chosen if not versions_of(made, s["id"]) and s["id"] not in made["pending"]]
    return chosen


# ---------------------------------------------------------------------------------------------
# KIE (Suno Sounds and Suno music)
# ---------------------------------------------------------------------------------------------

KIE_ERRORS = {
    401: "KIE didn't accept the API key.",
    402: "Not enough KIE credits. Top up at kie.ai.",
    404: "KIE couldn't find that task.",
    422: "KIE didn't accept the request: {msg}",
    429: "KIE is busy (too many requests). Try again in a minute.",
    433: "This KIE key has reached its limit.",
    455: "KIE's service is down right now. Try again later.",
}


class Kie:
    def __init__(self, key: str | None = None):
        self.key = key or kie_key()
        if not self.key:
            raise SoundLabError("No KIE API key. Set KIE_API_KEY in Windows, or add the key in the app's Settings.")

    def _call(self, method: str, path: str, body: dict | None = None, timeout: float = 60):
        req = urllib.request.Request(
            KIE_BASE + path, method=method,
            data=json.dumps(body).encode("utf-8") if body is not None else None,
            headers={"Authorization": f"Bearer {self.key}", "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                reply = json.load(r)
        except urllib.error.HTTPError as exc:
            try:
                reply = json.loads(exc.read().decode("utf-8", "replace"))
            except Exception:
                raise SoundLabError(f"KIE answered with HTTP error {exc.code}.") from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise SoundLabError(f"Can't reach KIE: {getattr(exc, 'reason', exc)}") from exc
        code = reply.get("code")
        if code != 200:
            msg = reply.get("msg") or "unknown error"
            raise SoundLabError(KIE_ERRORS.get(code, "KIE error {code}: {msg}").format(code=code, msg=msg))
        return reply.get("data")

    def balance(self) -> float:
        return float(self._call("GET", "/api/v1/chat/credit", timeout=20))

    def submit(self, sound: dict) -> str:
        model, inputs = request_for(sound)
        return self._call("POST", "/api/v1/jobs/createTask", {"model": model, "input": inputs})["taskId"]

    def record(self, task: str) -> dict:
        return self._call("GET", f"/api/v1/jobs/recordInfo?taskId={task}", timeout=30)


def request_for(sound: dict) -> tuple[str, dict]:
    """The KIE model and input for one sound (field names from KIE's schemas, 30 Nov 2026)."""
    engine = sound["engine"]
    prompt = (sound.get("prompt") or "").strip()
    if engine == "suno-sounds":
        inputs = {"model": "V6", "prompt": prompt[:500], "sound_loop": bool(sound.get("loop"))}
        if sound.get("bpm"):
            inputs["sound_tempo"] = int(sound["bpm"])
        if sound.get("key") and sound["key"] != "Any":
            inputs["sound_key"] = sound["key"]
        return ENGINES[engine]["model"], inputs
    if engine == "suno-music":
        inputs = {"model": "V6", "custom_mode": True, "instrumental": True,
                  "title": (sound.get("name") or sound["id"])[:80], "style": prompt[:1000],
                  "negative_tags": "vocals, singing, lyrics, spoken words"}
        if sound.get("seconds"):
            inputs["duration"] = int(min(360, max(10, round(float(sound["seconds"])))))
        return ENGINES[engine]["model"], inputs
    raise SoundLabError(f"{sound['id']}: KIE doesn't make '{engine}' sounds.")


def result_clips(record: dict) -> list[str]:
    """Audio URLs of a finished KIE task (Suno puts them in response.data[].audio_url)."""
    response = record.get("response") or {}
    if not response and record.get("resultJson"):
        try:
            response = json.loads(record["resultJson"])
        except (TypeError, ValueError):
            response = {}
    clips = [c.get("audio_url") for c in (response.get("data") or []) if isinstance(c, dict) and c.get("audio_url")]
    return clips or list(response.get("resultUrls") or [])


def download(url: str, path: Path) -> None:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Game Sound Lab)"})
    tmp = path.with_suffix(path.suffix + ".part")
    try:
        with urllib.request.urlopen(req, timeout=180) as r, open(tmp, "wb") as f:
            shutil.copyfileobj(r, f)
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        tmp.unlink(missing_ok=True)
        raise SoundLabError(f"Couldn't download the sound from KIE: {getattr(exc, 'reason', exc)}") from exc
    tmp.replace(path)


def url_suffix(url: str) -> str:
    suffix = Path(url.split("?")[0]).suffix.lower()
    return suffix if suffix in (".mp3", ".wav", ".ogg", ".flac", ".m4a") else ".mp3"


# ---------------------------------------------------------------------------------------------
# Progress: one bar for a whole making job
# ---------------------------------------------------------------------------------------------

# Seconds a GTX 1070 needs in Local mode (measured 30 Nov - 1 Dec 2026). They share the bar out between the sounds
# and give the first guess of the time left; after the first steps the guess follows the real speed of the PC.
LOCAL_LOAD_S = 40.0  # loading the model onto the GPU (15-46 s, faster when the files are still in memory)
LOCAL_STEP_S = (0.163, 0.00144, 7.34e-7)  # one step: a + b f + c f^2 for f latent frames (128: 0.36 s, 272: 0.61 s,
                                          # 1024: 2.41 s; attention grows faster than the window)
LOCAL_DECODE_S = (1.0, 0.0085)  # turning one version into audio: a + b x latent frames kept
LOCAL_SAVE_S = (1.0, 0.05)  # cleaning and checking one version: a + b x seconds of sound
GUESS_S = {"synth": 0.5, "freesound": 5.0, "suno-sounds": 60.0, "suno-music": 150.0}  # the other engines, per sound
LOCAL_VERSIONS = 2  # versions per sound in Local mode


def local_steps() -> int:
    return int(load_settings().get("local_steps") or 100)


def local_seconds(sound: dict) -> float:
    return round(max(0.5, min(LOCAL_MAX_SECONDS, target_seconds(sound))), 2)


def local_version_s(seconds: float, steps: int, frames: int | None = None, kept: int | None = None) -> tuple:
    """(denoising, decoding, saving) seconds for one Local version on a GTX 1070. Without the frames the
    engine reports, they are worked out the way local_engine.window_frames does (44.1 kHz, 2048 per frame)."""
    if frames is None or kept is None:
        per_second = 44100 / 2048
        frames = min(1024, max(128, -(-math.ceil((seconds + 2.0) * per_second) // 16) * 16))
        kept = min(frames, math.ceil(seconds * per_second))
    a, b, c = LOCAL_STEP_S
    return (steps * (a + b * frames + c * frames * frames), LOCAL_DECODE_S[0] + LOCAL_DECODE_S[1] * kept,
            LOCAL_SAVE_S[0] + LOCAL_SAVE_S[1] * seconds)


class Tracker:
    """Follows a making job and reports it as one bar. progress(info) gets a dict with:
    fraction (0-1 of the whole job), stage (loading / making / sending / waiting / done), id, sound and
    sounds (this is sound 3 of 7), eta (seconds left, None when it can't be known, e.g. while KIE works)
    and, in Local mode, version / versions and step / steps. Every sound weighs what it should take."""

    def __init__(self, progress, plan: list[tuple[dict, str]]):
        self.progress = progress
        self.ids = [s["id"] for s, _ in plan]
        self.weight = {s["id"]: self.guess(s, engine) for s, engine in plan}
        self.done = dict.fromkeys(self.ids, 0.0)
        self.load = LOCAL_LOAD_S if any(engine == "local" for _, engine in plan) else 0.0
        self.loaded = 0.0
        self.paid = [s["id"] for s, engine in plan if ENGINES.get(engine, {}).get("kie")]
        self.clock = None  # (time, work done) once measurable work began: the time left follows the real speed
        self.last = (0.0, None)

    @staticmethod
    def guess(sound: dict, engine: str) -> float:
        if engine == "local":
            return LOCAL_VERSIONS * sum(local_version_s(local_seconds(sound), local_steps()))
        return GUESS_S.get(engine, 5.0)

    def work(self) -> float:
        return sum(self.done.values()) + self.loaded

    def fraction(self) -> float:
        total = sum(self.weight.values()) + self.load
        return min(1.0, self.work() / total) if total else 0.0

    def eta(self) -> float | None:
        if any(self.done[sid] < self.weight[sid] for sid in self.paid):
            return None  # KIE takes from 20 seconds to a few minutes: no honest guess
        left = max(0.0, sum(self.weight.values()) + self.load - self.work())
        if self.clock:
            started, before = self.clock
            worked = self.work() - before
            if worked > 5.0:
                left *= min(5.0, max(0.2, (time.time() - started) / worked))
        return left

    def start_clock(self) -> None:
        if not self.clock:
            self.clock = (time.time(), self.work())

    def set(self, sid: str, seconds: float) -> None:
        """This much of the sound's (estimated) work is done."""
        if sid in self.done:
            self.done[sid] = min(self.weight[sid], max(self.done[sid], seconds))

    def finish(self, sid: str) -> None:
        if sid in self.done:
            self.done[sid] = self.weight[sid]

    def report(self, stage: str, sid: str | None = None, force: bool = False, **extra) -> None:
        if not self.progress:
            return
        key = (stage, sid, extra.get("version"))
        if not force and key == self.last[1] and time.time() - self.last[0] < 0.3 and stage != "done":
            return  # at most about 3 updates a second for the same piece of work
        self.last = (time.time(), key)
        info = {"fraction": 1.0 if stage == "done" else self.fraction(), "stage": stage, "id": sid,
                "sound": self.ids.index(sid) + 1 if sid in self.ids else None, "sounds": len(self.ids),
                "eta": None if stage == "done" else self.eta(), **extra}
        self.progress(info)


# ---------------------------------------------------------------------------------------------
# Making sounds
# ---------------------------------------------------------------------------------------------

def make(project: str, ids: list[str], progress=None, timeout: float = 600, mode: str | None = None) -> dict:
    """Make the given sounds in a mode (paid / free / local; default = the saved mode). Paid sounds
    cost KIE credits (checked against the balance first). progress(info) is called as it goes (see
    Tracker). Returns made / failed / pending / skipped / credits."""
    mode = mode or current_mode()
    data = load_list(project)
    by_id = {s["id"]: s for s in data["sounds"]}
    missing = [i for i in ids if i not in by_id]
    if missing:
        raise SoundLabError("Not in the sound list: " + ", ".join(missing))
    plan = [(by_id[i], engine_for(by_id[i], mode)) for i in dict.fromkeys(ids)]
    result = {"made": [], "failed": [], "pending": [], "credits": 0.0, "mode": mode,
              "skipped": [s["id"] for s, engine in plan if not engine]}
    plan = [(s, engine) for s, engine in plan if engine]
    plan.sort(key=lambda p: {"synth": 0, "freesound": 0, "local": 1}.get(p[1], 2))  # the order they are made in
    track = Tracker(progress, plan)
    if not any(engine == "local" for _, engine in plan):
        track.start_clock()  # Local starts its clock at the first GPU step instead (loading the model varies a lot)

    for s, engine in plan:  # synth and Freesound: one at a time, right here
        if engine not in ("synth", "freesound"):
            continue
        track.report("making", s["id"], force=True)
        try:
            if engine == "synth":
                make_synth(project, s)
            else:
                make_freesound(project, s)
            result["made"].append(s["id"])
        except SoundLabError as exc:
            result["failed"].append(f"{s['id']} ({exc})")
        track.finish(s["id"])

    local = [s for s, engine in plan if engine == "local"]
    if local:  # one run of the GPU worker for all of them, so the model loads once
        got = make_local(project, local, track)
        result["made"] += got["made"]
        result["failed"] += got["failed"]

    kie_sounds = [s for s, engine in plan if ENGINES[engine]["kie"]]
    if kie_sounds:
        kie = Kie()
        need = sum(ENGINES[s["engine"]]["credits"] for s in kie_sounds)
        have = kie.balance()
        if have < need:
            raise SoundLabError(f"Not enough KIE credits: this needs {need:g}, and {have:g} are left.")
        for s in kie_sounds:
            track.report("sending", s["id"], force=True)
            task = kie.submit(s)
            made = load_made(project)
            made["pending"][s["id"]] = {"task": task, "engine": s["engine"], "submitted": now()}
            save_made(project, made)  # saved at once: if the app closes, collect() still finds it
            time.sleep(0.6)  # KIE allows 20 new tasks per 10 seconds
        got = collect(project, wait=timeout, only=[s["id"] for s in kie_sounds], kie=kie, track=track)
        for key in ("made", "failed", "pending"):
            result[key] += got[key]
        result["credits"] += got["credits"]
    track.report("done")
    return result


def collect(project: str, progress=None, wait: float = 0, only: list[str] | None = None,
            kie: Kie | None = None, track: Tracker | None = None) -> dict:
    """Fetch KIE tasks that were sent but not saved yet. wait = seconds to keep polling (0 = look once)."""
    made = load_made(project)
    pending = {sid: p for sid, p in made["pending"].items() if only is None or sid in only}
    result = {"made": [], "failed": [], "pending": [], "credits": 0.0}
    if not pending:
        return result
    kie = kie or Kie()
    by_id = {s["id"]: s for s in load_list(project, strict=False).get("sounds", [])}
    if track is None:
        track = Tracker(progress, [(by_id.get(sid) or {"id": sid}, p.get("engine") or "suno-sounds")
                                   for sid, p in pending.items()])
    waiting = len(pending)

    def tell(force: bool = False) -> None:
        track.report("waiting", None, force=force, back=waiting - len(pending), paid=waiting)
    tell(force=True)
    deadline = time.time() + wait
    while pending:
        for sid, info in list(pending.items()):
            try:
                record = kie.record(info["task"])
            except SoundLabError:
                continue  # network hiccup: try again next round
            state = record.get("state")
            if state == "success":
                sound = by_id.get(sid) or {"id": sid, "name": sid, "engine": info.get("engine")}
                urls = result_clips(record)
                credits = float(record.get("creditsConsumed") or ENGINES.get(info.get("engine"), {}).get("credits", 0))
                try:
                    for url in urls:
                        store_version(project, sound, lambda path, u=url: download(u, path), url_suffix(url),
                                      info.get("engine", ""), credits / max(1, len(urls)), info["task"])
                except SoundLabError as exc:
                    result["failed"].append(f"{sid} ({exc})")
                else:
                    result["made"].append(sid)
                    result["credits"] += credits
                made = load_made(project)
                made["pending"].pop(sid, None)
                made["spent_credits"] = round(made.get("spent_credits", 0.0) + credits, 3)
                save_made(project, made)
                pending.pop(sid)
                track.finish(sid)
                tell(force=True)
            elif state == "fail":
                made = load_made(project)
                made["pending"].pop(sid, None)
                save_made(project, made)
                pending.pop(sid)
                result["failed"].append(f"{sid} ({record.get('failMsg') or record.get('failCode') or 'failed'})")
                track.finish(sid)
                tell(force=True)
        if not pending or time.time() >= deadline:
            break
        time.sleep(4)
        tell()
    result["pending"] = list(pending)
    return result


def make_synth(project: str, sound: dict) -> dict:
    variation = next_version(project, load_made(project), sound["id"])
    audio = render_synth(sound.get("synth") or "click", variation)
    return store_version(project, sound, lambda path: encode(audio, path), ".wav", "synth")


# ---------------------------------------------------------------------------------------------
# Free mode: CC0 sounds from Freesound.org (no attribution needed, fine for paid games)
# ---------------------------------------------------------------------------------------------

def freesound_search(sound: dict, count: int = 2, skip: set | None = None) -> list[dict]:
    key = freesound_key()
    if not key:
        raise SoundLabError("Free mode needs a free Freesound API key: make one at freesound.org/apiv2/apply, "
                            "then add it in the app's Settings (or set FREESOUND_API_KEY).")
    low, high = FREESOUND_SECONDS[kind_of(sound)]
    query = urllib.parse.urlencode({
        "query": search_words(sound),
        "filter": f'license:"Creative Commons 0" duration:[{low} TO {high}]',
        "fields": "id,name,previews,duration,license,username,url", "sort": "score", "page_size": 15})
    req = urllib.request.Request(f"{FREESOUND_API}/search/text/?{query}",
                                 headers={"Authorization": f"Token {key}", "User-Agent": "Game Sound Lab"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            reply = json.load(r)
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403):
            raise SoundLabError("Freesound didn't accept the API key.") from exc
        if exc.code == 429:
            raise SoundLabError("Freesound's daily limit is reached. Try again tomorrow.") from exc
        raise SoundLabError(f"Freesound answered with HTTP error {exc.code}.") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise SoundLabError(f"Can't reach Freesound: {getattr(exc, 'reason', exc)}") from exc
    skip = skip or set()
    hits = [h for h in reply.get("results") or []
            if h.get("id") not in skip and (h.get("previews") or {}).get("preview-hq-mp3")]
    return hits[:count]


def make_freesound(project: str, sound: dict, count: int = 2) -> list[dict]:
    """Download the best CC0 matches as new versions (sounds used before are skipped)."""
    used = {v.get("source_id") for v in versions_of(load_made(project), sound["id"]) if v.get("source_id")}
    hits = freesound_search(sound, count, used)
    if not hits:
        raise SoundLabError(f'Freesound has no free (CC0) sound for "{search_words(sound)}". '
                            'Change the search words, or use Paid or Local mode.')
    versions = []
    for hit in hits:
        url = hit["previews"]["preview-hq-mp3"]
        versions.append(store_version(
            project, sound, lambda path, u=url: download(u, path), ".mp3", "freesound",
            extra={"source_id": hit["id"], "source": hit.get("url") or f"https://freesound.org/s/{hit['id']}/",
                   "title": hit.get("name"), "author": hit.get("username"), "license": "CC0"}))
    return versions


# ---------------------------------------------------------------------------------------------
# Local mode: Stable Audio Open on this PC's NVIDIA GPU (a separate Python made by setup-local.cmd)
# ---------------------------------------------------------------------------------------------

def local_status(timeout: float = 180) -> dict:
    """installed / ready / reason (frozen, not_installed, broken, no_gpu, no_model, ready) plus GPU details."""
    if FROZEN:
        return {"installed": False, "ready": False, "reason": "frozen"}
    if not LOCAL_PYTHON.is_file():
        return {"installed": False, "ready": False, "reason": "not_installed"}
    try:
        r = subprocess.run([str(LOCAL_PYTHON), str(LOCAL_WORKER), "--check"], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=timeout, stdin=subprocess.DEVNULL)
        info = json.loads(r.stdout.strip().splitlines()[-1])
    except (subprocess.TimeoutExpired, IndexError, ValueError) as exc:
        return {"installed": True, "ready": False, "reason": "broken", "error": str(exc)[-300:]}
    info["installed"] = True
    info["ready"] = bool(info.get("cuda") and info.get("model"))
    info["reason"] = "ready" if info["ready"] else ("no_gpu" if not info.get("cuda") else "no_model")
    return info


def make_local(project: str, sounds: list[dict], track: Tracker | None = None, count: int = LOCAL_VERSIONS) -> dict:
    """Make every sound on the GPU in one run of local_engine.py, so the model loads only once. Each version is
    cleaned and saved as soon as it is ready, while the GPU already works on the next one."""
    if FROZEN:
        raise SoundLabError("Local mode works only in the source version of Game Sound Lab for now "
                            "(Windows with an NVIDIA GPU). See the README on GitHub.")
    if not LOCAL_PYTHON.is_file():
        raise SoundLabError("The Local engine isn't installed yet. Run setup-local.cmd once (see the README).")
    track = track or Tracker(None, [(s, "local") for s in sounds])
    work = project_dir(project) / "raw" / "_local"
    work.mkdir(parents=True, exist_ok=True)
    steps = local_steps()
    jobs = []
    for s in sounds:
        kind = kind_of(s)
        negative = "low quality, noise, distortion" + (", music" if kind in ("sfx", "loop") and s.get("section") != "music" else "")
        jobs.append({"id": s["id"], "prompt": s.get("prompt") or s.get("name"), "negative": negative, "count": count,
                     "seconds": local_seconds(s), "seed": int(time.time() * 1000) % 1_000_000})
    job_file = work / "job.json"
    job_file.write_text(json.dumps({"out_dir": str(work), "steps": steps, "sounds": jobs}, indent=1), encoding="utf-8")
    by_id = {s["id"]: s for s in sounds}
    order = [s["id"] for s in sounds]
    share = {sid: local_version_s(local_seconds(s), steps) for sid, s in by_id.items()}  # one version's parts
    saved: dict[str, int] = {}
    failed, errors, tail = [], [], []
    current = None  # (id, version, versions) the GPU works on
    track.report("loading", None, force=True)
    proc = subprocess.Popen([str(LOCAL_PYTHON), str(LOCAL_WORKER), "--job", str(job_file)], stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
                            stdin=subprocess.DEVNULL)
    for line in proc.stdout:  # the worker's lines: LOADING, PLAN, START, STEP, FILE, ERROR, DONE (see local_engine.py)
        line = line.strip()
        word, _, rest = line.partition(" ")
        if word == "STEP" and current:
            sid, _, counted = rest.partition(" ")
            step, of = (int(x) for x in counted.split("/"))
            _, version, versions = current
            track.set(sid, (version - 1) * sum(share[sid]) + step / of * share[sid][0])
            track.start_clock()  # timed from the first step on: the GPU's warm-up doesn't count
            track.report("making", sid, version=version, versions=versions, step=step, steps=of)
            continue
        tail = (tail + [line])[-5:] if line else tail
        if word == "PLAN":
            sid, versions, frames, kept, plan_steps = rest.split()
            if sid in by_id:  # the real window sizes: a better share of the bar per sound
                share[sid] = local_version_s(local_seconds(by_id[sid]), int(plan_steps), int(frames), int(kept))
                track.weight[sid] = int(versions) * sum(share[sid])
            track.loaded = track.load  # the model is on the GPU now
        elif word == "START":
            sid, _, versions_part = rest.split()  # <id> <n>/<all> <version>/<versions>
            version, versions = (int(x) for x in versions_part.split("/"))
            for earlier in order[:order.index(sid)] if sid in order else []:
                track.finish(earlier)  # made or failed: either way it is behind us
            current = (sid, version, versions)
            track.set(sid, (version - 1) * sum(share[sid]))
            track.report("making", sid, force=True, version=version, versions=versions, step=0, steps=steps)
        elif word == "FILE":
            sid, _, path = rest.partition(" ")
            try:
                store_version(project, by_id[sid], lambda dst, src=Path(path): shutil.move(str(src), str(dst)), ".wav",
                              "local", extra={"model": "stable-audio-open-1.0"})
                saved[sid] = saved.get(sid, 0) + 1
            except SoundLabError as exc:
                failed.append(f"{sid} ({exc})")
            if current and current[0] == sid:
                track.set(sid, current[1] * sum(share[sid]))
                track.report("making", sid, force=True, version=current[1], versions=current[2], step=steps, steps=steps)
        elif word == "ERROR":
            errors.append(rest)
    proc.wait()
    track.loaded = track.load
    for sid in order:
        track.finish(sid)
    why = errors[-1] if errors else (tail[-1] if tail else "the local engine stopped")
    failed += [f"{sid} ({why})" for sid in order if sid not in saved and not any(f.startswith(sid + " (") for f in failed)]
    return {"made": [sid for sid in order if sid in saved], "failed": failed}


def import_file(project: str, sid: str, src: Path) -> dict:
    """Add your own audio file (any format ffmpeg reads) as a new version of a sound."""
    data = load_list(project, strict=False)
    sound = next((s for s in data.get("sounds", []) if s.get("id") == sid), None)
    if sound is None:
        raise SoundLabError(f"{sid} is not in the sound list.")
    src = Path(src)
    if not src.is_file():
        raise SoundLabError(f"File not found: {src}")
    return store_version(project, sound, lambda path: shutil.copyfile(src, path), src.suffix or ".wav", "import")


def reclean(project: str, ids: list[str] | None = None) -> int:
    """Clean every made version again from its raw file (after changing the cleaning rules)."""
    folder = project_dir(project)
    by_id = {s["id"]: s for s in load_list(project, strict=False).get("sounds", [])}
    made = load_made(project)
    count = 0
    for sid, entry in made["sounds"].items():
        if ids and sid not in ids:
            continue
        kind = kind_of(by_id.get(sid, {}))
        for v in entry.get("versions", []):
            clean = folder / v["clean"]
            clean_file(folder / v["raw"], clean, kind)
            v["check"] = check_file(clean, kind)
            count += 1
    save_made(project, made)
    return count


def export(project: str) -> tuple[Path, list[dict]]:
    """Copy the picked version of each sound to the final folder with a readable name, plus sounds.json."""
    folder = project_dir(project)
    data = load_list(project, strict=False)
    made = load_made(project)
    final = folder / "final"
    final.mkdir(exist_ok=True)
    uploads = roblox_log(project)["uploads"]
    saved = []
    for s in data.get("sounds", []):
        n = picked_of(made, s.get("id"))
        version = next((v for v in versions_of(made, s.get("id")) if v["n"] == n), None)
        if not version:
            continue
        name = safe_filename(f"{s['id']} {s.get('name', '')}") + ".ogg"
        shutil.copyfile(folder / version["clean"], final / name)
        saved.append({"id": s["id"], "name": s.get("name", ""), "file": name, "version": n,
                      "section": s.get("section"), "kind": kind_of(s), "loop": kind_of(s) == "loop",
                      "when": s.get("when", ""), "roblox_asset_id": uploads.get(s["id"], {}).get(n)})
    (final / "sounds.json").write_text(json.dumps({"game": data.get("game", {}), "sounds": saved},
                                                  indent=2, ensure_ascii=False), encoding="utf-8")
    return final, saved


# ---------------------------------------------------------------------------------------------
# Adding the sounds to the Roblox game. Claude Code does it through Roblox Studio (skill game-sound-list):
# it uploads each picked version with Open Cloud and puts it into the game. It reads roblox-plan.json
# (written here) and adds one line per step to roblox-log.txt, which the app turns into progress bars:
#   uploaded <ID> <version> <asset id>     the picked version is on Roblox now
#   failed <ID> <version> <reason>         the upload didn't work
#   placed <ID> <asset id> <where>         the game plays this upload now (where = folder / script paths)
#   done                                   Claude has finished for now
# ---------------------------------------------------------------------------------------------

ROBLOX_PLAN = "roblox-plan.json"
ROBLOX_LOG = "roblox-log.txt"
ROBLOX_FORMAT = "game-sound-lab/roblox-1"
ROBLOX_BUSY_S = 600  # the log changed this recently and has no "done" line yet: Claude is still at work
ROBLOX_FOLDER = "SoundService.GameSoundLab"  # one Sound per id, named by the id
ROBLOX_MODULE = "ReplicatedStorage.GameSoundLab"  # Sounds.play("PLY-01", part) for the game's scripts


def roblox_log(project: str) -> dict:
    """What roblox-log.txt says: uploads {id: {version: asset id}}, failed {id: (version, reason)},
    placed {id: (asset id, where)}, finished (the last line is "done") and changed (file time)."""
    state = {"uploads": {}, "failed": {}, "placed": {}, "finished": False, "changed": None}
    path = project_dir(project) / ROBLOX_LOG
    try:
        text = path.read_text(encoding="utf-8-sig", errors="replace")
        state["changed"] = path.stat().st_mtime
    except FileNotFoundError:
        return state

    def number(text: str) -> str | None:
        found = re.search(r"\d+", text)
        return found.group(0) if found else None

    for line in text.splitlines():
        parts = line.strip().split(maxsplit=3)
        if not parts:
            continue
        word = parts[0].lower()
        state["finished"] = word == "done"
        if word in ("uploaded", "failed") and len(parts) >= 3:
            sid, version = parts[1], number(parts[2])
            if not version:
                continue
            if word == "uploaded" and len(parts) == 4 and number(parts[3]):
                state["uploads"].setdefault(sid, {})[int(version)] = number(parts[3])
                if state["failed"].get(sid, (None,))[0] == int(version):
                    state["failed"].pop(sid)
            elif word == "failed":
                state["failed"][sid] = (int(version), parts[3] if len(parts) == 4 else "")
        elif word == "placed" and len(parts) >= 3 and number(parts[2]):
            state["placed"][parts[1]] = (number(parts[2]), parts[3] if len(parts) == 4 else "")
    return state


def roblox_status(project: str) -> dict:
    """How far adding the picked sounds to the game is: one row per picked sound (state in_game /
    uploaded / failed / to_upload), the counts, and whether Claude is working on it right now."""
    data = load_list(project, strict=False)
    made = load_made(project)
    log = roblox_log(project)
    rows = []
    for s in data.get("sounds", []):
        sid = s.get("id")
        n = picked_of(made, sid)
        if not n or not any(v["n"] == n for v in versions_of(made, sid)):
            continue
        asset = log["uploads"].get(sid, {}).get(n)
        placed = log["placed"].get(sid)
        failed = log["failed"].get(sid)
        if asset and placed and placed[0] == asset:
            state = "in_game"
        elif asset:
            state = "uploaded"
        elif failed and failed[0] == n:
            state = "failed"
        else:
            state = "to_upload"
        rows.append({"id": sid, "name": s.get("name", ""), "version": n, "asset_id": asset, "state": state,
                     "error": failed[1] if state == "failed" else "", "where": placed[1] if placed else ""})
    changed = log["changed"]
    return {"rows": rows, "picked": len(rows), "uploaded": sum(1 for r in rows if r["asset_id"]),
            "in_game": sum(1 for r in rows if r["state"] == "in_game"),
            "failed": [r for r in rows if r["state"] == "failed"], "started": changed is not None,
            "finished": log["finished"],
            "busy": bool(changed) and not log["finished"] and time.time() - changed < ROBLOX_BUSY_S}


def roblox_name(sound: dict) -> str:
    """The asset's name on Roblox: the sound's name and id, at most 50 characters."""
    sid, name = sound["id"], " ".join(str(sound.get("name") or "").split())
    room = 50 - len(sid) - 3
    return f"{name[:room].rstrip()} ({sid})" if name and room > 3 else sid[:50]


def roblox_plan(project: str) -> tuple[Path, dict]:
    """Write roblox-plan.json for Claude Code: the game, and for every picked sound the file to upload,
    its Roblox name and description, its state, and what is known about where it plays."""
    folder = project_dir(project)
    data = load_list(project, strict=False)
    made = load_made(project)
    status = roblox_status(project)
    by_id = {s["id"]: s for s in data.get("sounds", [])}
    game = data.get("game", {})
    sounds = []
    for row in status["rows"]:
        s = by_id[row["id"]]
        version = next(v for v in versions_of(made, row["id"]) if v["n"] == row["version"])
        kind = kind_of(s)
        description = f"{game.get('name') or project}: {s.get('when') or s.get('name', '')} Made with Game Sound Lab."
        sounds.append({
            "id": row["id"], "name": s.get("name", ""), "version": row["version"], "state": row["state"],
            "asset_id": row["asset_id"], "file": str((folder / version["clean"]).resolve()), "contentType": "audio/ogg",
            "displayName": roblox_name(s), "description": description[:1000],
            "kind": kind, "looped": kind == "loop" or bool(s.get("loop")) or "loop" in str(s.get("length", "")).lower(),
            "volume": 0.5, "section": s.get("section") or "", "status": s.get("status", ""),
            "when": s.get("when", ""), "trigger": s.get("trigger") or "", "old_asset": s.get("asset") or "",
            "note": s.get("note", ""), "placed_at": row["where"]})
    plan = {"format": ROBLOX_FORMAT, "game": {k: game.get(k) for k in ("name", "place_id")}, "written": now(),
            "log": str((folder / ROBLOX_LOG).resolve()), "folder": ROBLOX_FOLDER, "module": ROBLOX_MODULE,
            "to_upload": sum(1 for x in sounds if x["state"] in ("to_upload", "failed")),
            "to_place": sum(1 for x in sounds if x["state"] != "in_game"), "sounds": sounds}
    path = folder / ROBLOX_PLAN
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(plan, indent=1, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)
    return path, status


def roblox_summary(status: dict) -> str:
    total = status["picked"]
    if not total:
        return "No sound is picked yet: only picked sounds go into the game."
    pct = lambda n: f"{100 * n / total:.0f}%"  # noqa: E731
    text = (f"{total} picked sound(s): {status['uploaded']} uploaded to Roblox ({pct(status['uploaded'])}), "
            f"{status['in_game']} in the game ({pct(status['in_game'])}).")
    if status["failed"]:
        text += " Not uploaded: " + "; ".join(f"{r['id']} ({r['error'] or 'failed'})" for r in status["failed"]) + "."
    return text


# ---------------------------------------------------------------------------------------------
# Cleaning: cut silence, set loudness, join loops (ffmpeg does the decoding and encoding)
# ---------------------------------------------------------------------------------------------

def run_ffmpeg(args: list[str], data: bytes | None = None, what: str = "audio") -> subprocess.CompletedProcess:
    feed = {"input": data} if data is not None else {"stdin": subprocess.DEVNULL}  # ffmpeg must never wait for keys
    r = subprocess.run([tool("ffmpeg"), "-hide_banner", *args], capture_output=True, **feed)
    if r.returncode != 0:
        err = r.stderr.decode("utf-8", "replace").strip().splitlines()
        raise SoundLabError(f"ffmpeg couldn't process {what}: {err[-1] if err else 'unknown error'}")
    return r


def decode(path: Path, channels: int) -> np.ndarray:
    r = run_ffmpeg(["-v", "error", "-i", str(path), "-ac", str(channels), "-ar", str(SAMPLE_RATE),
                    "-f", "f32le", "-"], what=Path(path).name)
    return np.frombuffer(r.stdout, dtype="<f4").reshape(-1, channels).copy()


def encode(x: np.ndarray, path: Path, audio_filter: str | None = None) -> None:
    """Write float audio (frames x channels): .ogg = Vorbis (gapless loops in Roblox), .wav = 16-bit."""
    path = Path(path)
    codec = ["-c:a", "pcm_s16le"] if path.suffix.lower() == ".wav" else ["-c:a", "libvorbis", "-q:a", "5"]
    args = ["-v", "error", "-y", "-f", "f32le", "-ar", str(SAMPLE_RATE), "-ac", str(x.shape[1]), "-i", "-"]
    if audio_filter:
        args += ["-af", audio_filter]
    run_ffmpeg(args + ["-ar", str(SAMPLE_RATE), *codec, str(path)], np.ascontiguousarray(x, "<f4").tobytes(), path.name)


def trim(x: np.ndarray, keep_start: float = 0.004, keep_end: float = 0.06) -> np.ndarray:
    loud = np.flatnonzero(np.max(np.abs(x), axis=1) >= 10 ** (SILENCE_DB / 20))
    if loud.size == 0:
        return x[:0]
    start = max(0, int(loud[0]) - int(keep_start * SAMPLE_RATE))
    end = min(len(x), int(loud[-1]) + 1 + int(keep_end * SAMPLE_RATE))
    return x[start:end]


def fade(x: np.ndarray, fade_in: float = 0.003, fade_out: float = 0.04) -> np.ndarray:
    n = len(x)
    fi, fo = min(n, max(1, int(fade_in * SAMPLE_RATE))), min(n, max(1, int(fade_out * SAMPLE_RATE)))
    x = x.copy()
    x[:fi] *= np.linspace(0.0, 1.0, fi, endpoint=False, dtype=np.float32)[:, None]
    x[n - fo:] *= np.linspace(1.0, 0.0, fo, dtype=np.float32)[:, None]
    return x


def loopify(x: np.ndarray, crossfade: float = 1.0) -> np.ndarray:
    """Equal-power crossfade of the last second into the first: the result's end flows into its start."""
    n, cf = len(x), int(crossfade * SAMPLE_RATE)
    if n < 3 * cf:
        cf = n // 4
    if cf < 2:
        return x
    t = (np.arange(cf, dtype=np.float32) + 0.5) / cf
    out_gain, in_gain = np.cos(t * np.pi / 2)[:, None], np.sin(t * np.pi / 2)[:, None]
    return np.concatenate([x[cf:n - cf], x[n - cf:] * out_gain + x[:cf] * in_gain])


def loudnorm_filter(x: np.ndarray, target: float, true_peak: float) -> str:
    """Two-pass EBU R128 loudness: measure first, then a linear gain to the target."""
    base = f"loudnorm=I={target}:TP={true_peak}:LRA=11"
    r = subprocess.run([tool("ffmpeg"), "-hide_banner", "-f", "f32le", "-ar", str(SAMPLE_RATE), "-ac", str(x.shape[1]),
                        "-i", "-", "-af", base + ":print_format=json", "-f", "null", "-"],
                       input=np.ascontiguousarray(x, "<f4").tobytes(), capture_output=True)
    m = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", r.stderr.decode("utf-8", "replace"), re.S)
    if not m:
        return base
    j = json.loads(m.group(0))
    if any(str(j.get(k, "")).endswith("inf") for k in ("input_i", "input_tp", "input_thresh")):
        return base
    return (f"{base}:measured_I={j['input_i']}:measured_TP={j['input_tp']}:measured_LRA={j['input_lra']}:"
            f"measured_thresh={j['input_thresh']}:offset={j['target_offset']}:linear=true")


def clean_file(src: Path, dst: Path, kind: str) -> None:
    spec = CLEAN.get(kind, CLEAN["sfx"])
    x = decode(src, spec["channels"])
    if kind == "loop":
        x = loopify(trim(x, keep_start=0.0, keep_end=0.0), spec["crossfade"])
    else:
        x = trim(x, keep_start=0.0 if kind == "music" else 0.004, keep_end=spec["keep_end"])
        if len(x):
            x = fade(x, 0.003, spec["fade_out"])
    if len(x) < SAMPLE_RATE * 0.02:
        raise SoundLabError(f"{Path(src).name} is silent (nothing louder than {SILENCE_DB:g} dB).")
    if "peak_db" in spec:
        peak = float(np.max(np.abs(x))) or 1e-9
        gain = 10 ** (spec["peak_db"] / 20) / peak
        encode(x * gain, dst)
        _, true_peak = loudness(dst)  # encoding can overshoot (square waves, sharp hits): lower it once more
        if true_peak is not None and true_peak > spec["peak_db"] + 0.5:
            encode(x * gain * 10 ** ((spec["peak_db"] - true_peak - 0.3) / 20), dst)
    else:
        encode(x, dst, loudnorm_filter(x, spec["lufs"], spec["true_peak"]))


# ---------------------------------------------------------------------------------------------
# Checking: is a file game-ready?
# ---------------------------------------------------------------------------------------------

def probe(path: Path) -> dict:
    """Length, sample rate, channels and codec, read from what 'ffmpeg -i' prints (no ffprobe needed)."""
    r = subprocess.run([tool(), "-hide_banner", "-i", str(path)], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL)
    dur = re.search(r"Duration: (\d+):(\d+):(\d+(?:\.\d+)?)", r.stderr)
    audio = re.search(r"Audio: (\w+)[^\n]*?, (\d+) Hz, ([^,\n]+)", r.stderr)
    if not dur or not audio:
        raise SoundLabError(f"FFmpeg couldn't read {Path(path).name}.")
    layout = audio.group(3).strip()
    count = re.match(r"(\d+) channels", layout)
    channels = 1 if layout == "mono" else 2 if layout.startswith("stereo") else int(count.group(1)) if count else (
        6 if layout.startswith("5.1") else 2)
    seconds = int(dur.group(1)) * 3600 + int(dur.group(2)) * 60 + float(dur.group(3))
    return {"seconds": seconds, "rate": int(audio.group(2)), "channels": channels, "codec": audio.group(1)}


def silences(path: Path, seconds: float) -> tuple[float, float]:
    r = subprocess.run([tool("ffmpeg"), "-hide_banner", "-nostats", "-i", str(path), "-af",
                        f"silencedetect=noise={SILENCE_DB:g}dB:d=0.01", "-f", "null", "-"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL)
    starts = [float(x) for x in re.findall(r"silence_start: (-?[\d.]+)", r.stderr)]
    ends = [float(x) for x in re.findall(r"silence_end: ([\d.]+)", r.stderr)]
    lead = ends[0] if starts and starts[0] <= 0.005 and ends else 0.0
    tail = 0.0
    if starts and (len(ends) < len(starts) or abs(ends[-1] - seconds) < 0.02):
        tail = max(0.0, seconds - starts[-1])
    return lead, tail


def loudness(path: Path) -> tuple[float | None, float | None]:
    r = subprocess.run([tool("ffmpeg"), "-hide_banner", "-nostats", "-i", str(path), "-af",
                        "loudnorm=print_format=json", "-f", "null", "-"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL)
    m = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", r.stderr, re.S)
    if not m:
        return None, None
    j = json.loads(m.group(0))

    def num(v):
        try:
            f = float(v)
            return round(f, 1) if np.isfinite(f) else None
        except (TypeError, ValueError):
            return None
    return num(j.get("input_i")), num(j.get("input_tp"))


def check_file(path: Path, kind: str) -> dict:
    info = probe(path)
    lead, tail = silences(path, info["seconds"])
    lufs, true_peak = loudness(path)
    out = {"seconds": round(info["seconds"], 2), "channels": info["channels"], "rate": info["rate"],
           "start_silence_ms": round(lead * 1000), "end_silence_ms": round(tail * 1000),
           "lufs": lufs, "true_peak": true_peak}
    if kind == "loop":
        x = decode(path, info["channels"])
        out["seam_jump"] = round(float(np.max(np.abs(x[-1] - x[0]))), 3) if len(x) else 0.0
    notes = []
    if out["start_silence_ms"] > 10:
        notes.append("late_start")
    if true_peak is not None and true_peak > -1.0:
        notes.append("too_loud")
    if kind == "sfx" and out["seconds"] > 4:
        notes.append("long_effect")
    if kind == "loop" and out.get("seam_jump", 0) > 0.05:
        notes.append("loop_click")
    if info["rate"] > 48000:
        notes.append("rate")
    if out["seconds"] > 420:
        notes.append("too_long")
    out["notes"] = notes
    return out


# ---------------------------------------------------------------------------------------------
# Synth: small, free menu sounds (no AI)
# ---------------------------------------------------------------------------------------------

def render_synth(preset: str, variation: int = 1) -> np.ndarray:
    """Mono float audio for a synth preset. Versions after the first are tuned a little differently."""
    sr = SAMPLE_RATE
    rng = np.random.default_rng(1000 + variation)
    detune = 1.0 if variation <= 1 else 1.0 + (rng.random() - 0.5) * 0.08

    def axis(seconds):
        return np.arange(int(seconds * sr)) / sr

    def tone(freq, seconds, wave="sine", decay=8.0, attack=0.002, end_freq=None):
        t = axis(seconds)
        f = (np.full(len(t), freq) if end_freq is None else np.linspace(freq, end_freq, len(t))) * detune
        phase = 2 * np.pi * np.cumsum(f) / sr
        if wave == "square":
            y = np.sign(np.sin(phase)) * 0.6
        elif wave == "triangle":
            y = (2 / np.pi) * np.arcsin(np.sin(phase))
        else:
            y = np.sin(phase)
        return y * np.minimum(1.0, t / attack) * np.exp(-decay * t)

    def noise(seconds):
        return rng.uniform(-1.0, 1.0, int(seconds * sr))

    def sweep(x, start_hz, end_hz):  # one-pole low-pass with a moving cutoff (short sounds only)
        a = np.exp(-2 * np.pi * np.geomspace(start_hz, end_hz, len(x)) / sr)
        y, prev = np.empty_like(x), 0.0
        for i in range(len(x)):
            prev = (1 - a[i]) * x[i] + a[i] * prev
            y[i] = prev
        return y

    def mix(*parts):  # (signal, start in seconds)
        out = np.zeros(max(int(start * sr) + len(sig) for sig, start in parts))
        for sig, start in parts:
            i = int(start * sr)
            out[i:i + len(sig)] += sig
        return out

    if preset == "click":
        y = mix((noise(0.012) * np.exp(-axis(0.012) * 300), 0), (tone(2200, 0.03, "square", 160), 0))
    elif preset == "beep":
        y = tone(880, 0.14, "square", 12, attack=0.003)
    elif preset == "ding":
        y = tone(1568, 0.55, "sine", 8) + 0.35 * tone(3136, 0.55, "sine", 14)
    elif preset == "chime":
        y = mix((tone(988, 0.16, "triangle", 12), 0), (tone(1319, 0.5, "triangle", 7), 0.09))
    elif preset == "error":
        y = tone(170, 0.32, "square", 7, attack=0.004, end_freq=120)
    elif preset == "sparkle":
        y = mix((tone(2200, 0.03, "square", 160), 0), (tone(2637, 0.25, "sine", 16), 0.03),
                (tone(3136, 0.25, "sine", 16), 0.08), (tone(3951, 0.3, "sine", 14), 0.13))
    elif preset in ("whoosh-up", "whoosh-down"):
        lo, hi = (300, 6000) if preset == "whoosh-up" else (6000, 300)
        y = sweep(noise(0.32), lo, hi)
        y *= np.sin(np.linspace(0, np.pi, len(y))) ** 2
    else:
        raise SoundLabError(f"Unknown synth preset '{preset}'. Use one of: {', '.join(SYNTH_PRESETS)}")
    peak = float(np.max(np.abs(y))) or 1.0
    return (0.9 * y / peak).astype(np.float32)[:, None]


# ---------------------------------------------------------------------------------------------
# Command line
# ---------------------------------------------------------------------------------------------

def time_left(seconds: float | None) -> str:
    if seconds is None or seconds < 5:
        return ""
    if seconds < 57.5:
        return f"about {max(5, round(seconds / 5) * 5)} s left"
    return f"about {max(1, round(seconds / 60))} min left"


def describe_progress(info: dict) -> str:
    stage, sid = info.get("stage"), info.get("id")
    if stage == "loading":
        text = "loading the model onto the GPU"
    elif stage == "waiting":
        text = f"waiting for KIE: {info.get('back', 0)} of {info.get('paid', 0)} back"
    elif stage == "done":
        text = "done"
    else:
        text = f"{'sending ' if stage == 'sending' else ''}{sid} (sound {info.get('sound')} of {info.get('sounds')})"
        if info.get("steps"):
            text += (f", version {info.get('version')} of {info.get('versions')},"
                     f" step {info.get('step')} of {info.get('steps')}")
    left = time_left(info.get("eta"))
    return f"[{info.get('fraction', 0) * 100:3.0f}%] {text}" + (f", {left}" if left else "")


_PRINTED = {"key": None, "step": 0}


def print_progress(info: dict) -> None:
    """Progress on the command line: one line when new work starts, then one every 25 steps."""
    key = (info.get("stage"), info.get("id"), info.get("version"), info.get("back"))
    step = info.get("step") or 0
    if key == _PRINTED["key"] and step - _PRINTED["step"] < 25:
        return
    _PRINTED.update(key=key, step=step)
    print("  " + describe_progress(info), flush=True)


def describe_check(check: dict) -> str:
    parts = [f"{check['seconds']:.2f} s", "mono" if check["channels"] == 1 else "stereo",
             f"starts after {check['start_silence_ms']} ms",
             f"{check['lufs']} LUFS" if check.get("lufs") is not None else "",
             f"peak {check['true_peak']} dB" if check.get("true_peak") is not None else ""]
    if "seam_jump" in check:
        parts.append(f"loop seam {check['seam_jump']}")
    notes = ", ".join(check.get("notes") or []) or "game-ready"
    return " | ".join(p for p in parts if p) + f" | {notes}"


def cli(argv: list[str] | None = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    ap = argparse.ArgumentParser(prog="soundlab", description="Game Sound Lab: make game-ready sounds from a sound list.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("projects", help="list the games")
    sub.add_parser("balance", help="KIE credits left")
    sub.add_parser("local-check", help="is the Local engine installed and ready?")
    sub.add_parser("mode", help="show or change how sounds are made").add_argument("mode", nargs="?", choices=MODES)
    for name in ("validate", "status", "collect", "export", "roblox"):
        sub.add_parser(name).add_argument("project")
    for name in ("cost", "make"):
        p = sub.add_parser(name)
        p.add_argument("project")
        p.add_argument("--ids", help="comma-separated sound ids")
        p.add_argument("--priority", choices=PRIORITIES)
        p.add_argument("--remake", action="store_true", help="also sounds that already have versions")
        p.add_argument("--mode", choices=MODES, help="paid, free or local (default: the saved mode)")
        if name == "make":
            p.add_argument("--yes", action="store_true", help="don't ask before spending credits")
    p = sub.add_parser("clean")
    p.add_argument("project")
    p.add_argument("--ids")
    p = sub.add_parser("import")
    p.add_argument("project")
    p.add_argument("id")
    p.add_argument("file")
    p = sub.add_parser("pick")
    p.add_argument("project")
    p.add_argument("id")
    p.add_argument("version", type=int)
    args = ap.parse_args(argv)
    ids = [i.strip() for i in (getattr(args, "ids", None) or "").split(",") if i.strip()] or None

    try:
        if args.cmd == "projects":
            names = list_projects()
            print("\n".join(names) if names else f"No games yet. Sound lists go in {PROJECTS_DIR}\\<game>\\soundlist.json")
        elif args.cmd == "balance":
            credits = Kie().balance()
            print(f"KIE balance: {credits:g} credits (about ${usd(credits)})")
        elif args.cmd == "mode":
            if args.mode:
                save_setting("mode", args.mode)
            print(f"Mode: {current_mode()}")
        elif args.cmd == "local-check":
            print(json.dumps(local_status(), indent=1))
        elif args.cmd == "validate":
            problems = validate(load_list(args.project, strict=False))
            print("The sound list is fine." if not problems else "Problems:\n- " + "\n- ".join(problems))
            return 1 if problems else 0
        elif args.cmd == "status":
            rows = status_rows(args.project)
            for r in rows:
                state = ("picked v%s" % r["picked"]) if r["picked"] else (f"{r['versions']} version(s)" if r["versions"]
                         else ("waiting at KIE" if r["pending"] else ("to make" if r["makeable"] else r["engine"])))
                print(f"{r['id']:<16} {r['priority']:<6} {r['engine']:<12} {state:<16} {r['name']}")
            made = load_made(args.project)
            print(f"\n{sum(1 for r in rows if r['versions'])} of {len(rows)} sounds have versions, "
                  f"{sum(1 for r in rows if r['picked'])} picked. Spent: {made['spent_credits']:g} credits "
                  f"(about ${usd(made['spent_credits'])}).")
        elif args.cmd in ("cost", "make"):
            mode = args.mode or current_mode()
            chosen = select(args.project, ids, args.priority, args.remake)
            est = estimate(chosen, mode)
            if not chosen:
                print("Nothing to make (already made, or nothing makeable matches).")
                return 0
            print(f"Mode: {mode}. {est['count']} sound(s): {', '.join(s['id'] for s in chosen)}")
            if est["kie"]:
                print(f"Cost: {est['credits']:g} KIE credits (about ${est['usd']}) for {est['kie']} AI sound(s); "
                      f"{est['free']} more are free. Each AI request gives 2 versions.")
            else:
                print("Cost: free.")
            if args.cmd == "cost":
                return 0
            if est["kie"] and not args.yes:
                if input("Make them now? Type yes: ").strip().lower() not in ("yes", "y"):
                    print("Nothing was made.")
                    return 1
            result = make(args.project, [s["id"] for s in chosen], print_progress, mode=mode)
            print(f"Made: {', '.join(result['made']) or '-'} for {result['credits']:g} credits (about ${usd(result['credits'])}).")
            if result["failed"]:
                print("Not made: " + "; ".join(result["failed"]))
            if result["pending"]:
                print("Still at KIE (run collect later): " + ", ".join(result["pending"]))
        elif args.cmd == "collect":
            result = collect(args.project, print_progress, wait=300)
            print(f"Fetched: {', '.join(result['made']) or '-'}. Still waiting: {', '.join(result['pending']) or '-'}.")
        elif args.cmd == "clean":
            print(f"Cleaned {reclean(args.project, ids)} version(s) again.")
        elif args.cmd == "import":
            v = import_file(args.project, args.id, Path(args.file))
            print(f"Added {args.id} version {v['n']}: {describe_check(v['check'])}")
        elif args.cmd == "pick":
            pick(args.project, args.id, args.version)
            print(f"Picked version {args.version} of {args.id}.")
        elif args.cmd == "export":
            folder, saved = export(args.project)
            print(f"Saved {len(saved)} picked sound(s) to {folder}")
        elif args.cmd == "roblox":
            path, status = roblox_plan(args.project)
            print(roblox_summary(status))
            print(f"Plan for Claude Code: {path}")
            print(f"Log, one line per step: {project_dir(args.project) / ROBLOX_LOG}")
    except SoundLabError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(cli())
