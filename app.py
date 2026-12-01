r"""
Game Sound Lab app - sounds and music made for your game.

Claude Code scans the game in Roblox Studio and writes its sound list (skill: game-sound-list). This
window opens the list, makes each sound, cleans it so it is game-ready, lets you listen and pick, and
saves the picked sounds for Roblox. How sounds are made is your choice:
  Paid   KIE (Suno Sounds / Suno music): best quality, costs credits
  Free   built-in synth for menu sounds + free CC0 sounds from Freesound.org
  Local  Stable Audio Open on this PC's NVIDIA GPU (setup-local.cmd once), free per sound

Start it with "Game Sound Lab.cmd" or the desktop shortcut. It runs only on this PC
(http://127.0.0.1:7861). The interface speaks English, Uyghur, Turkish, Arabic and Dutch (texts in
locales\<code>.json). "Check for updates" pulls new versions from GitHub, then restarts the app.
"""
from __future__ import annotations

import argparse
import html
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import traceback
import urllib.request
import webbrowser
from pathlib import Path

import soundlab as sl

if sys.stdout is None or sys.stderr is None:  # the built exe has no console: messages go to a log file instead
    try:
        _log_path = sl.settings_dir() / "log.txt"
        _log_path.parent.mkdir(parents=True, exist_ok=True)
        if _log_path.is_file() and _log_path.stat().st_size > 1_000_000:
            _log_path.unlink()
        _log = open(_log_path, "a", encoding="utf-8", buffering=1)
    except OSError:
        _log = open(os.devnull, "w", encoding="utf-8")
    sys.stdout = sys.stdout or _log
    sys.stderr = sys.stderr or _log

APP_TITLE = "Game Sound Lab"
VERSION = "1.0.0"
DEFAULT_PORT = 7861  # Voice Clone uses 7860
ICON_PNG = sl.RESOURCES / "assets" / "game_sound_lab.png"
LOCALES_DIR = sl.RESOURCES / "locales"
UI_LANGUAGES = ["en", "ug", "tr", "ar", "nl"]
SKILL_SRC = sl.RESOURCES / "skill" / "game-sound-list" / "SKILL.md"
SKILL_DEST = Path.home() / ".claude" / "skills" / "game-sound-list" / "SKILL.md"
REPO = "TahirjanAnwar/game-sound-lab"
RELEASES_PAGE = f"https://github.com/{REPO}/releases/latest"
RELEASES_API = f"https://api.github.com/repos/{REPO}/releases/latest"
EXE_ASSET = "GameSoundLab.exe"
ROBLOX_MARKS = {"in_game": " 🎮", "uploaded": " ⬆️", "failed": " ⚠️"}  # shown after "⭐ v2" in the table
ROBLOX_PHRASE = "add the sounds to my game"  # what to tell Claude Code (skill game-sound-list)

os.environ.setdefault("GRADIO_ANALYTICS_ENABLED", "False")
import gradio as gr  # noqa: E402  (imported after the environment is set)

WORK_LOCK = threading.Lock()  # one making job or update at a time
STATE = {"port": DEFAULT_PORT, "balance": None, "balance_at": 0.0}


# ---------------------------------------------------------------------------------------------
# Interface languages and preferences (settings.json, shared with soundlab.py)
# ---------------------------------------------------------------------------------------------

def load_prefs() -> dict:
    prefs = {"ui_language": "en", "appearance": "dark"}
    prefs.update({k: v for k, v in sl.load_settings().items() if k in ("ui_language", "appearance")})
    if prefs["ui_language"] not in UI_LANGUAGES:
        prefs["ui_language"] = "en"
    if prefs["appearance"] not in ("dark", "light", "system"):
        prefs["appearance"] = "dark"
    return prefs


def save_pref(key: str, value) -> None:
    if sl.load_settings().get(key) != value:
        try:
            sl.save_setting(key, value)
        except OSError:
            pass


def page_prefs():
    prefs = load_prefs()
    return prefs["ui_language"], prefs["appearance"]


def load_locales() -> dict:
    texts = {}
    for code in UI_LANGUAGES:
        path = LOCALES_DIR / f"{code}.json"
        try:
            texts[code] = json.loads(path.read_text(encoding="utf-8"))
        except Exception as exc:  # a broken translation file must not stop the app
            print(f"Could not read {path.name}: {exc}", flush=True)
            texts[code] = {}
    return texts


TEXTS = load_locales()


def t(lang: str | None, key: str, **values) -> str:
    """Text for `key` in the interface language (falls back to English)."""
    text = TEXTS.get(lang or "en", {}).get(key) or TEXTS["en"].get(key, key)
    if values:
        try:
            return text.format(**values)
        except (KeyError, IndexError, ValueError):
            return text
    return text


def ltr(text) -> str:
    """Keep ids, versions and paths in one left-to-right piece inside Uyghur/Arabic text."""
    return f"⁦{text}⁩"


def title_md(lang: str) -> str:
    return f"# 🎧 Game Sound Lab\n{t(lang, 'subtitle')}"


def look_choices(lang: str):
    return [(t(lang, "look_dark"), "dark"), (t(lang, "look_light"), "light"), (t(lang, "look_system"), "system")]


def mode_choices(lang: str):
    return [(t(lang, "mode_paid"), "paid"), (t(lang, "mode_free"), "free"), (t(lang, "mode_local"), "local")]


def priority_choices(lang: str):
    return [(t(lang, "all"), "all")] + [(t(lang, f"prio_{p}"), p) for p in sl.PRIORITIES]


def show_choices(lang: str):
    return [(t(lang, f"show_{k}"), k) for k in ("all", "todo", "made", "picked", "nothing")]


def section_choices(project: str | None, lang: str):
    choices = [(t(lang, "all"), "all")]
    try:
        choices += [(name, sid) for sid, name in sl.sections(sl.load_list(project, strict=False))]
    except sl.SoundLabError:
        pass
    return choices


def table_headers(lang: str):
    return [t(lang, k) for k in ("col_id", "col_sound", "col_priority", "col_engine", "col_made", "col_picked")]


# ---------------------------------------------------------------------------------------------
# Look: readable font, dark / light / system mode, right-to-left for Uyghur and Arabic
# ---------------------------------------------------------------------------------------------

THEME = gr.themes.Soft(
    primary_hue="amber", secondary_hue="indigo", neutral_hue="slate", text_size=gr.themes.sizes.text_lg,
    font=["Segoe UI", "system-ui", "-apple-system", "Arial", "sans-serif"],  # built into Windows, covers Arabic script
    font_mono=["Cascadia Mono", "Consolas", "monospace"])

CSS = """
.gradio-container {max-width: 1440px !important; margin: 0 auto;}
#title h1 {margin: 0 0 2px 0;}
#title p {margin: 0; opacity: .8;}
#mode-md, #update-md {font-size: .92em;}
#make-all-btn {min-height: 52px; font-size: 1.05em;}
#make-btn {min-height: 48px;}
#refresh-btn {max-height: 44px; align-self: center; margin-top: 22px;}
#sound-table table, #sound-table td, #sound-table th, #sound-table span {font-family: var(--font) !important;}
#sound-md h3 {margin: 0 0 4px 0;}
html[dir="rtl"] .gradio-container {font-size: 1.04em;}
/* Gradio writes progress in a monospace font, which can't join Uyghur and Arabic letters */
.progress-level-inner, .progress-text {font-family: var(--font) !important;}
#job-md .progress-level-inner, #result-md .progress-level-inner {font-size: 1.02em; line-height: 1.5;}
.gsl-roblox {border: 1px solid var(--border-color-primary); border-radius: var(--radius-lg); padding: 12px 16px;
  background: var(--block-background-fill);}
.gsl-roblox p {margin: 6px 0;}
.gsl-bar {margin: 10px 0;}
.gsl-bar-head {display: flex; justify-content: space-between; gap: 12px; margin-bottom: 4px;}
.gsl-bar-head span:last-child {opacity: .85; font-variant-numeric: tabular-nums;}
.gsl-bar-track {height: 12px; border-radius: 6px; background: var(--border-color-primary); overflow: hidden;}
.gsl-bar-fill {height: 100%; border-radius: 6px; background: var(--color-accent); transition: width .6s ease;}

/* Uyghur gets a font made for Uyghur instead of Segoe UI's generic Arabic letters (same as Voice Clone). */
@font-face {font-family: "GSL Uyghur"; unicode-range: ARABIC_SCRIPT;
  src: local("UKIJ Tuz Tom"), local("UKIJTuzTom"), local("ALKATIP Basma Tom"), local("ALKATIPBasmaTom");}
@font-face {font-family: "GSL Uyghur Windows"; unicode-range: ARABIC_SCRIPT; size-adjust: 160%;
  font-weight: 100 549; src: local("Microsoft Uighur"), local("MicrosoftUighur");}
@font-face {font-family: "GSL Uyghur Windows"; unicode-range: ARABIC_SCRIPT; size-adjust: 160%;
  font-weight: 550 900; src: local("Microsoft Uighur Bold"), local("MicrosoftUighur-Bold");}
html[lang="ug"] .gradio-container {
  --font: "GSL Uyghur", "GSL Uyghur Windows", "Segoe UI", system-ui, sans-serif !important;}
""".replace("ARABIC_SCRIPT", "U+0600-06FF, U+0750-077F, U+FB50-FDFF, U+FE70-FEFF")

HEAD = """
<script>
(function () {
  var media = window.matchMedia('(prefers-color-scheme: dark)');
  window.gslApplyTheme = function (mode) {
    mode = mode || localStorage.getItem('gsl-theme') || 'dark';
    localStorage.setItem('gsl-theme', mode);
    var dark = mode === 'dark' || (mode === 'system' && media.matches);
    document.body.classList.toggle('dark', dark);
    document.querySelectorAll('gradio-app').forEach(function (el) { el.classList.toggle('dark', dark); });
  };
  window.gslApplyLanguage = function (lang) {
    lang = lang || localStorage.getItem('gsl-ui-lang') || 'en';
    localStorage.setItem('gsl-ui-lang', lang);
    document.documentElement.lang = lang;
    document.documentElement.dir = (lang === 'ar' || lang === 'ug') ? 'rtl' : 'ltr';
  };
  media.addEventListener('change', function () { setTimeout(function () { window.gslApplyTheme(); }, 50); });
  new MutationObserver(function () {   // prompts are English: text boxes follow what is typed
    document.querySelectorAll('textarea:not([dir]), input[type=text]:not([dir])').forEach(function (el) {
      el.setAttribute('dir', 'auto');
    });
  }).observe(document.documentElement, {childList: true, subtree: true});
  document.addEventListener('DOMContentLoaded', function () { window.gslApplyTheme(); window.gslApplyLanguage(); });
})();
</script>
"""

RELOAD_JS = """() => {
  const start = Date.now();
  const wait = (ms) => new Promise((r) => setTimeout(r, ms));
  (async () => {
    await wait(6000);
    while (Date.now() - start < 180000) {
      try { const r = await fetch('/config', {cache: 'no-store'}); if (r.ok) { location.reload(); return; } } catch (e) {}
      await wait(1500);
    }
  })();
  return [];
}"""


# ---------------------------------------------------------------------------------------------
# Status texts: mode, balance, local engine
# ---------------------------------------------------------------------------------------------

def balance_text(lang: str, fresh: bool = False) -> str:
    if not sl.kie_key():
        return t(lang, "paid_no_key")
    if fresh or STATE["balance"] is None or time.time() - STATE["balance_at"] > 60:
        try:
            STATE["balance"] = sl.Kie().balance()
            STATE["balance_at"] = time.time()
        except sl.SoundLabError as exc:
            return t(lang, "paid_error", error=str(exc))
    credits = STATE["balance"]
    return t(lang, "paid_ready", credits=f"{credits:g}", usd=sl.usd(credits))


def mode_text(mode: str, lang: str, fresh: bool = False) -> str:
    if mode == "paid":
        return balance_text(lang, fresh)
    if mode == "free":
        return t(lang, "free_ready") if sl.freesound_key() else t(lang, "free_no_key")
    if sl.FROZEN:
        return t(lang, "local_frozen")
    return t(lang, "local_installed") if sl.LOCAL_PYTHON.is_file() else t(lang, "local_not_installed")


def skill_text(lang: str) -> str:
    if not SKILL_DEST.is_file():
        return t(lang, "skill_missing")
    try:
        same = SKILL_SRC.read_bytes() == SKILL_DEST.read_bytes()
    except OSError:
        same = False
    return t(lang, "skill_installed", path=ltr(SKILL_DEST)) if same else t(lang, "skill_old")


def install_skill(lang: str) -> str:
    try:
        SKILL_DEST.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(SKILL_SRC, SKILL_DEST)
    except OSError as exc:
        raise gr.Error(str(exc))
    return skill_text(lang)


def local_check_text(lang: str) -> str:
    info = sl.local_status()
    if info["reason"] == "ready":
        return t(lang, "local_ready", gpu=info.get("gpu") or "GPU", vram=info.get("vram_gb") or "?")
    return t(lang, f"local_{info['reason']}", error=info.get("error") or "")


# ---------------------------------------------------------------------------------------------
# The sound table and the sound panel
# ---------------------------------------------------------------------------------------------

def current_project(project: str | None) -> str | None:
    return project if project in sl.list_projects() else None


def shown_sounds(project, prio, show, section) -> list[dict]:
    if not current_project(project):
        return []
    data = sl.load_list(project, strict=False)
    made = sl.load_made(project)
    mode = sl.current_mode()
    out = []
    for s in data.get("sounds", []):
        sid = s.get("id")
        versions = len(sl.versions_of(made, sid))
        picked = sl.picked_of(made, sid)
        engine = sl.engine_for(s, mode)
        if prio not in (None, "all") and s.get("priority") != prio:
            continue
        if section not in (None, "all") and (s.get("section") or "other") != section:
            continue
        if show == "todo" and not (engine and not versions):
            continue
        if show == "made" and not (versions and not picked):
            continue
        if show == "picked" and not picked:
            continue
        if show == "nothing" and engine:
            continue
        out.append(s)
    return out


def table_value(project, prio, show, section, lang):
    """(table value, ids in table order)."""
    if not current_project(project):
        return {"headers": table_headers(lang), "data": []}, []
    made = sl.load_made(project)
    mode = sl.current_mode()
    on_roblox = {r["id"]: r["state"] for r in sl.roblox_status(project)["rows"]}
    rows, ids = [], []
    for s in shown_sounds(project, prio, show, section):
        sid = s["id"]
        versions = len(sl.versions_of(made, sid))
        picked = sl.picked_of(made, sid)
        engine = sl.engine_for(s, mode) or s.get("engine")
        made_text = str(versions) if versions else ("⏳" if sid in made["pending"] else "–")
        mark = ROBLOX_MARKS.get(on_roblox.get(sid), "")
        rows.append([sid, s.get("name", ""), t(lang, f"prio_{s.get('priority')}"), t(lang, f"engine_{engine}"),
                     made_text, f"⭐ v{picked}{mark}" if picked else ""])
        ids.append(sid)
    return {"headers": table_headers(lang), "data": rows}, ids


def make_all_button(project, prio, show, section, lang, armed=False):
    todo = [s for s in shown_sounds(project, prio, show, section)
            if sl.engine_for(s) and not sl.versions_of(sl.load_made(project), s["id"])] if current_project(project) else []
    if not todo:
        return gr.update(value=t(lang, "make_all_none"), interactive=False, variant="secondary")
    est = sl.estimate(todo)
    if est["kie"]:
        key = "make_all_confirm" if armed else "make_all_paid"
        return gr.update(value=t(lang, key, count=est["count"], credits=f"{est['credits']:g}", usd=est["usd"]),
                         interactive=True, variant="stop" if armed else "primary")
    return gr.update(value=t(lang, "make_all_free", count=est["count"]), interactive=True, variant="primary")


def find_sound(project, sid) -> dict | None:
    if not current_project(project) or not sid:
        return None
    return next((s for s in sl.load_list(project, strict=False).get("sounds", []) if s.get("id") == sid), None)


def version_label(v: dict, picked) -> str:
    return f"v{v['n']}" + (" ⭐" if v["n"] == picked else "")


def version_view(project, sid, n, raw, lang):
    """(audio path, info markdown) for one version."""
    made = sl.load_made(project)
    v = next((v for v in sl.versions_of(made, sid) if str(v["n"]) == str(n)), None)
    if not v:
        return None, ""
    folder = sl.project_dir(project)
    try:
        path = sl.preview_file(folder / (v["raw"] if raw else v["clean"]))  # Macs get a .wav copy to play
    except sl.SoundLabError:
        path = folder / (v["raw"] if raw else v["clean"])
    c = v.get("check") or {}
    lines = [t(lang, "metrics", seconds=f"{c.get('seconds', 0):.2f}", channels=t(lang, "mono" if c.get("channels") == 1 else "stereo"),
               start=c.get("start_silence_ms", "?"), lufs=c.get("lufs") if c.get("lufs") is not None else "–",
               peak=c.get("true_peak") if c.get("true_peak") is not None else "–")]
    notes = c.get("notes") or []
    lines.append("⚠️ " + ", ".join(t(lang, f"note_{n_}") for n_ in notes) if notes else t(lang, "check_ok"))
    engine = v.get("engine", "")
    if engine == "freesound" and v.get("source"):
        lines.append(t(lang, "from_freesound", title=v.get("title") or "?", url=v["source"], author=v.get("author") or "?"))
    elif engine in ("suno-sounds", "suno-music"):
        lines.append(t(lang, "from_kie", credits=f"{v.get('credits', 0):g}", usd=sl.usd(v.get("credits", 0)), made=ltr(v.get("made", ""))))
    elif engine:
        lines.append(t(lang, f"from_{engine}") if f"from_{engine}" in TEXTS["en"] else engine)
    if raw:
        lines.append(t(lang, "raw_note"))
    return str(path), "  \n".join(lines)


def make_button(sound, lang):
    engine = sl.engine_for(sound) if sound else None
    if not engine:
        return gr.update(visible=False)
    if engine in ("suno-sounds", "suno-music"):
        credits = sl.ENGINES[engine]["credits"]
        return gr.update(visible=True, value=t(lang, "make_one_paid", credits=f"{credits:g}", usd=sl.usd(credits)))
    return gr.update(visible=True, value=t(lang, f"make_one_{engine}"))


def panel(project, sid, lang, version=None, raw=False):
    """Updates for: sound_md, edit_group, prompt, search, loop, bpm, key, seconds, make_btn,
    versions, audio, version_md, listen_group."""
    sound = find_sound(project, sid)
    if not sound:
        return (t(lang, "pick_a_sound"), gr.update(visible=False), gr.update(value=""), gr.update(value=""),
                gr.update(value=False), gr.update(value=None), gr.update(value=None), gr.update(value=None),
                gr.update(visible=False), gr.update(choices=[], value=None), None, "", gr.update(visible=False))
    made = sl.load_made(project)
    versions = sl.versions_of(made, sid)
    picked = sl.picked_of(made, sid)
    engine_now = sl.engine_for(sound)
    chips = " · ".join([t(lang, f"prio_{sound.get('priority')}"), t(lang, f"status_{sound.get('status')}"),
                        t(lang, f"kind_{sl.kind_of(sound)}"), t(lang, f"engine_{engine_now or sound.get('engine')}")])
    lines = [f"### {ltr(sound['id'])} · {sound.get('name', '')}", chips, f"**{t(lang, 'when')}:** {sound.get('when', '')}"]
    if sound.get("length"):
        lines.append(f"**{t(lang, 'length')}:** {ltr(sound['length'])}")
    if sound.get("note"):
        lines.append(f"**{t(lang, 'note')}:** {sound['note']}")
    if sound.get("asset"):
        lines.append(f"**{t(lang, 'asset')}:** `{sound['asset']}`")
    if sound.get("trigger"):
        lines.append(f"**{t(lang, 'trigger')}:** `{sound['trigger']}`")
    if not engine_now:
        why = sound.get("engine") if sound.get("engine") in sl.NOTHING_TO_MAKE else sound.get("status")
        lines.append("ℹ️ " + t(lang, "nothing_to_make", why=t(lang, f"why_{why}")))
    if sid in made["pending"]:
        lines.append("⏳ " + t(lang, "pending_note"))
    elif engine_now and not versions:
        lines.append("🔸 " + t(lang, "no_versions"))
    on_roblox = next((r for r in sl.roblox_status(project)["rows"] if r["id"] == sid), None)
    if on_roblox and on_roblox["state"] != "to_upload":
        lines.append(roblox_state_text(on_roblox, lang))
    choices = [(version_label(v, picked), str(v["n"])) for v in versions]
    chosen = str(version) if version and any(str(v["n"]) == str(version) for v in versions) else (
        str(picked) if picked else (str(versions[-1]["n"]) if versions else None))
    audio, info = version_view(project, sid, chosen, raw, lang) if chosen else (None, t(lang, "no_versions"))
    editable = sl.makeable(sound)
    suno_sounds = sound.get("engine") == "suno-sounds"
    return ("  \n".join(lines), gr.update(visible=editable), gr.update(value=sound.get("prompt", "")),
            gr.update(value=sound.get("search", "")),
            gr.update(value=bool(sound.get("loop")), visible=suno_sounds),
            gr.update(value=sound.get("bpm"), visible=suno_sounds),
            gr.update(value=sound.get("key") or "Any", visible=suno_sounds),
            gr.update(value=sound.get("seconds"), visible=sound.get("engine") == "suno-music" or sl.current_mode() == "local"),
            make_button(sound, lang), gr.update(choices=choices, value=chosen), audio, info,
            gr.update(visible=bool(versions)))


# ---------------------------------------------------------------------------------------------
# Button actions
# ---------------------------------------------------------------------------------------------

def time_left_text(seconds, lang) -> str:
    if seconds is None or seconds < 5:
        return ""
    if seconds < 57.5:
        return t(lang, "eta_seconds", n=max(5, round(seconds / 5) * 5))
    return t(lang, "eta_minutes", n=max(1, round(seconds / 60)))


def progress_text(info: dict, lang: str) -> str:
    """One line for the progress bar (Gradio adds the percentage after it)."""
    stage = info.get("stage")
    where = {"id": ltr(info.get("id") or ""), "sound": info.get("sound"), "sounds": info.get("sounds")}
    if stage == "loading":
        text = t(lang, "progress_loading")
    elif stage == "waiting":
        text = t(lang, "progress_waiting", back=info.get("back", 0), total=info.get("paid", 0))
    elif stage == "sending":
        text = t(lang, "progress_sending", **where)
    elif stage == "done":
        text = t(lang, "progress_done")
    elif info.get("steps"):
        text = t(lang, "progress_step", **where, version=info.get("version"), versions=info.get("versions"),
                 step=info.get("step"), steps=info.get("steps"))
    else:
        text = t(lang, "progress_making", **where)
    left = time_left_text(info.get("eta"), lang) if stage != "done" else ""
    return f"{text} · {left}" if left else text


def progress_callback(progress, lang):
    def cb(info: dict) -> None:
        progress(info.get("fraction", 0.0), desc=progress_text(info, lang))
    return cb


def run_job(job, lang="en"):
    """Run one making job at a time and turn errors into messages the window can show."""
    if not WORK_LOCK.acquire(blocking=False):
        raise gr.Error(t(lang, "busy"))
    try:
        return job()
    except gr.Error:
        raise
    except sl.SoundLabError as exc:
        raise gr.Error(str(exc))
    except Exception as exc:
        traceback.print_exc()
        raise gr.Error(f"{type(exc).__name__}: {exc}")
    finally:
        WORK_LOCK.release()


def summary_text(result: dict, lang: str) -> str:
    lines = []
    if result["made"]:
        lines.append(t(lang, "made_summary", count=len(result["made"]), ids=ltr(", ".join(result["made"])),
                       credits=f"{result['credits']:g}", usd=sl.usd(result["credits"])))
    if result["failed"]:
        lines.append(t(lang, "made_failed", list="; ".join(result["failed"])))
    if result["pending"]:
        lines.append(t(lang, "made_pending", list=ltr(", ".join(result["pending"]))))
    if not lines:
        lines.append(t(lang, "made_nothing"))
    return "  \n".join(lines)


def make_one(project, sid, prompt, search, loop, bpm, key, seconds, prio, show, section, lang,
             progress=gr.Progress()):
    if not current_project(project):
        raise gr.Error(t(lang, "err_no_project"))
    if not find_sound(project, sid):
        raise gr.Error(t(lang, "err_no_sound"))
    save_fields(project, sid, prompt, search, loop, bpm, key, seconds, lang)  # make what is on screen
    progress(0, desc=t(lang, "progress_start"))
    result = run_job(lambda: sl.make(project, [sid], progress_callback(progress, lang)), lang)
    table, ids = table_value(project, prio, show, section, lang)
    return (*panel(project, sid, lang), table, ids, summary_text(result, lang), mode_text(sl.current_mode(), lang, fresh=True),
            make_all_button(project, prio, show, section, lang))


def make_shown(project, prio, show, section, armed, lang, progress=gr.Progress()):
    if not current_project(project):
        raise gr.Error(t(lang, "err_no_project"))
    made = sl.load_made(project)
    todo = [s for s in shown_sounds(project, prio, show, section) if sl.engine_for(s) and not sl.versions_of(made, s["id"])]
    if not todo:
        raise gr.Error(t(lang, "make_all_none"))
    if sl.estimate(todo)["kie"] and not armed:  # paid: the first press only shows the price
        return (make_all_button(project, prio, show, section, lang, armed=True), True,
                gr.update(), gr.update(), gr.update(), gr.update())
    progress(0, desc=t(lang, "progress_start"))
    result = run_job(lambda: sl.make(project, [s["id"] for s in todo], progress_callback(progress, lang)), lang)
    table, ids = table_value(project, prio, show, section, lang)
    return (make_all_button(project, prio, show, section, lang), False, table, ids, summary_text(result, lang),
            mode_text(sl.current_mode(), lang, fresh=True))


def save_fields(project, sid, prompt, search, loop, bpm, key, seconds, lang) -> None:
    data = sl.load_list(project, strict=False)
    sound = next((s for s in data.get("sounds", []) if s.get("id") == sid), None)
    if sound is None:
        raise gr.Error(t(lang, "err_no_sound"))
    before = json.dumps(sound, sort_keys=True)
    if prompt is not None:
        sound["prompt"] = (prompt or "").strip()
    if search is not None:
        if (search or "").strip():
            sound["search"] = search.strip()
        else:
            sound.pop("search", None)
    if sound.get("engine") == "suno-sounds":
        sound["loop"] = bool(loop)
        if loop:
            sound["kind"] = "loop" if sound.get("kind") in (None, "sfx", "loop") else sound["kind"]
        elif sound.get("kind") == "loop":
            sound["kind"] = "sfx"
        sound["bpm"] = int(bpm) if bpm not in (None, "", 0) else None
        sound["key"] = key if key and key != "Any" else None
    if seconds not in (None, "", 0):
        sound["seconds"] = float(seconds)
    for field in ("bpm", "key", "seconds"):
        if sound.get(field) is None:
            sound.pop(field, None)
    if json.dumps(sound, sort_keys=True) == before:
        return
    problems = sl.validate(data)
    if problems:
        raise gr.Error("; ".join(problems[:3]))
    sl.save_list(project, data)


def save_sound(project, sid, prompt, search, loop, bpm, key, seconds, lang):
    if not find_sound(project, sid):
        raise gr.Error(t(lang, "err_no_sound"))
    save_fields(project, sid, prompt, search, loop, bpm, key, seconds, lang)
    return t(lang, "saved")


def pick_version(project, sid, version, prio, show, section, lang):
    if not version:
        raise gr.Error(t(lang, "no_versions"))
    sl.pick(project, sid, int(version))
    table, ids = table_value(project, prio, show, section, lang)
    return (*panel(project, sid, lang, version), table, ids)


def export_picked(project, lang):
    if not current_project(project):
        raise gr.Error(t(lang, "err_no_project"))
    folder, saved = sl.export(project)
    if not saved:
        return t(lang, "export_none")
    return t(lang, "export_done", count=len(saved), path=ltr(folder))


def open_folder(project, final=False):
    if current_project(project):
        folder = sl.project_dir(project) / ("final" if final else "")
        folder.mkdir(exist_ok=True)
        os.startfile(str(folder))


# ---------------------------------------------------------------------------------------------
# Add to game: Claude Code uploads the picked sounds and puts them into the game; this box follows it
# ---------------------------------------------------------------------------------------------

def bar_html(label: str, count: str, percent: float) -> str:
    return (f'<div class="gsl-bar"><div class="gsl-bar-head"><span>{html.escape(label)}</span>'
            f'<span>{html.escape(count)} · {percent:.0f}%</span></div>'
            f'<div class="gsl-bar-track"><div class="gsl-bar-fill" style="width:{percent:.1f}%"></div></div></div>')


def roblox_panel(project, lang) -> str:
    """The Add to game box: what to tell Claude, how many picked sounds are on Roblox and in the game,
    and whether Claude is at work. Empty until 🎮 Add to game was pressed (or Claude started)."""
    if not current_project(project):
        return ""
    folder = sl.project_dir(project)
    if not (folder / sl.ROBLOX_PLAN).is_file() and not (folder / sl.ROBLOX_LOG).is_file():
        return ""
    status = sl.roblox_status(project)
    total = status["picked"]
    if not total:
        return f'<div class="gsl-roblox"><p>{html.escape(t(lang, "roblox_none"))}</p></div>'
    phrase = f"<b><i>{html.escape(ROBLOX_PHRASE)}</i></b>"
    parts = ['<div class="gsl-roblox">',
             f"<p>{html.escape(t(lang, 'roblox_tell')).replace('{phrase}', phrase)}</p>",
             bar_html(t(lang, "roblox_uploaded"), t(lang, "roblox_count", done=status["uploaded"], total=total),
                      100 * status["uploaded"] / total),
             bar_html(t(lang, "roblox_in_game"), t(lang, "roblox_count", done=status["in_game"], total=total),
                      100 * status["in_game"] / total)]
    if status["failed"]:
        failed = "; ".join(f"{ltr(r['id'])} ({r['error'] or '?'})" for r in status["failed"])
        parts.append(f"<p>⚠️ {html.escape(t(lang, 'roblox_failed', list=failed))}</p>")
    if status["busy"]:
        parts.append(f"<p>⏳ {html.escape(t(lang, 'roblox_working'))}</p>")
    elif status["finished"]:
        parts.append(f"<p>✅ {html.escape(t(lang, 'roblox_finished'))}</p>")
    first_time = t(lang, "roblox_first_time", path=ltr(sl.DATA_DIR))
    for scope in ("asset:read", "asset:write"):  # keep them in one left-to-right piece in Uyghur and Arabic
        first_time = first_time.replace(scope, ltr(scope))
    parts.append(f"<p><small>{html.escape(first_time)}</small></p></div>")
    return "".join(parts)


def roblox_state_text(row: dict, lang: str) -> str:
    """The sound panel's line about Roblox (only for picked sounds that are uploaded or failed)."""
    if row["state"] == "failed":
        return "⚠️ " + t(lang, "roblox_state_failed", why=row["error"] or "?")
    key = "roblox_state_in_game" if row["state"] == "in_game" else "roblox_state_uploaded"
    return t(lang, key, asset=f"`rbxassetid://{row['asset_id']}`")


def roblox_stamp(project) -> tuple:
    """Changes when the box or the table should be drawn again: the log, the plan and made.json."""
    if not current_project(project):
        return ()
    folder = sl.project_dir(project)
    stamps = []
    for name in (sl.ROBLOX_LOG, sl.ROBLOX_PLAN, "made.json"):
        try:
            stamps.append((folder / name).stat().st_mtime_ns)
        except OSError:
            stamps.append(0)
    return (project, *stamps)


def add_to_game(project, prio, show, section, lang):
    if not current_project(project):
        raise gr.Error(t(lang, "err_no_project"))
    _, status = sl.roblox_plan(project)
    if not status["picked"]:
        raise gr.Error(t(lang, "roblox_none"))
    table, ids = table_value(project, prio, show, section, lang)
    return roblox_panel(project, lang), gr.Timer(active=True), [roblox_stamp(project), lang, int(time.time() // 60)], table, ids


def roblox_tick(project, prio, show, section, lang, seen):
    """Every few seconds while the box is open: draw it again when Claude wrote to the log (or once a
    minute, so 'Claude is working' ends by itself), and the table too when made.json or the log changed."""
    stamp, minute = roblox_stamp(project), int(time.time() // 60)
    old_stamp, old_lang, old_minute = (seen or [None, None, None])[:3]
    if list(stamp) == list(old_stamp or []) and lang == old_lang and minute == old_minute:
        return gr.skip(), gr.skip(), gr.skip(), seen
    if list(stamp) != list(old_stamp or []):
        table, ids = table_value(project, prio, show, section, lang)
    else:
        table, ids = gr.skip(), gr.skip()
    return roblox_panel(project, lang), table, ids, [stamp, lang, minute]


def save_key(name, value, lang):
    value = (value or "").strip()
    if not value:
        raise gr.Error(t(lang, "err_empty_key"))
    sl.save_setting(name, value)
    STATE["balance"] = None
    return t(lang, "key_saved"), gr.update(value="")


def key_info(lang):
    kie = t(lang, "key_from_windows") if os.environ.get("KIE_API_KEY") else (t(lang, "key_saved_here") if sl.kie_key() else t(lang, "key_missing"))
    fs = t(lang, "key_from_windows") if os.environ.get("FREESOUND_API_KEY") else (t(lang, "key_saved_here") if sl.freesound_key() else t(lang, "key_missing"))
    return kie, fs


def quit_app(lang):
    threading.Timer(1.0, lambda: os._exit(0)).start()
    return t(lang, "quit_message")


# ---------------------------------------------------------------------------------------------
# Updates from GitHub (same as Voice Clone)
# ---------------------------------------------------------------------------------------------

def git(*args, timeout: int = 60) -> tuple[int, str, str]:
    exe = shutil.which("git")
    if not exe:
        return 127, "", "git not found"
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GCM_INTERACTIVE="never")
    try:
        r = subprocess.run([exe, *args], cwd=str(sl.ROOT), capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=timeout, env=env)
        return r.returncode, (r.stdout or "").strip(), (r.stderr or "").strip()
    except subprocess.TimeoutExpired:
        return 124, "", "timed out"


def current_version() -> str:
    if sl.FROZEN:
        return VERSION
    code, out, _ = git("log", "-1", "--format=%h · %cs")
    return f"{VERSION} · {out}" if code == 0 and out else VERSION


def version_tuple(text: str) -> tuple:
    return tuple(int(n) for n in re.findall(r"\d+", text or "")[:3])


def latest_release() -> dict:
    """The newest release on GitHub (tag_name, html_url, body, assets). Raises OSError or ValueError."""
    request = urllib.request.Request(RELEASES_API, headers={"Accept": "application/vnd.github+json",
                                                            "User-Agent": f"GameSoundLab/{VERSION}"})
    with urllib.request.urlopen(request, timeout=20) as response:
        return json.loads(response.read().decode("utf-8"))


def install_exe_update(url: str) -> str:
    """Downloads the new GameSoundLab.exe next to this one and swaps them: a running exe can be renamed,
    not overwritten. Returns an error text, or "" when it worked (same way as Terjiman)."""
    current = Path(sys.executable)
    new = current.with_name(current.stem + ".new" + current.suffix)
    try:
        request = urllib.request.Request(url, headers={"User-Agent": f"GameSoundLab/{VERSION}"})
        with urllib.request.urlopen(request, timeout=600) as response, new.open("wb") as out:
            shutil.copyfileobj(response, out)
        if new.stat().st_size < 20_000_000:
            raise OSError("the download is incomplete")
        old = current.with_name(f"{current.stem}.old-{int(time.time())}{current.suffix}")
        current.rename(old)
        try:
            new.rename(current)
        except OSError:
            old.rename(current)
            raise
        return ""
    except OSError as error:
        try:
            new.unlink()
        except OSError:
            pass
        return short(str(error))


def short(text: str) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= 300 else text[:297] + "..."


def check_updates(lang):
    if sl.FROZEN:  # the built app: is there a newer release on GitHub?
        try:
            release = latest_release()
        except (OSError, ValueError) as exc:
            return t(lang, "upd_fetch_failed", error=short(str(exc))), gr.update(interactive=False)
        tag = str(release.get("tag_name") or "")
        if version_tuple(tag) > version_tuple(VERSION):
            STATE["release"] = release
            notes = [line.strip(" -*•\t") for line in str(release.get("body") or "").splitlines() if line.strip()]
            changes = "\n".join(["• " + tag] + ["• " + n for n in notes[:10]])
            return t(lang, "upd_available", count=1, changes=changes), gr.update(interactive=True)
        return t(lang, "upd_latest", version=ltr(VERSION)), gr.update(interactive=False)
    if not shutil.which("git"):
        return t(lang, "upd_no_git"), gr.update(interactive=False)
    if not (sl.ROOT / ".git").exists():
        return t(lang, "upd_not_repo"), gr.update(interactive=False)
    code, _, err = git("fetch", "--quiet", "origin", timeout=120)
    if code != 0:
        return t(lang, "upd_fetch_failed", error=short(err)), gr.update(interactive=False)
    code, count, err = git("rev-list", "--count", "HEAD..@{u}")
    if code != 0:
        return t(lang, "upd_fetch_failed", error=short(err)), gr.update(interactive=False)
    if int(count or "0") == 0:
        return t(lang, "upd_latest", version=ltr(current_version())), gr.update(interactive=False)
    _, changes, _ = git("log", "--format=• %s", "HEAD..@{u}")
    return t(lang, "upd_available", count=count, changes=changes), gr.update(interactive=True)


def install_release(lang):
    """Windows exe: download the new GameSoundLab.exe, swap it in and restart. Mac (a running .app can't
    replace itself), or no exe in the release: open the download page."""
    release = STATE.get("release") or {}
    tag = str(release.get("tag_name") or "")
    asset = next((a for a in release.get("assets") or [] if a.get("name") == EXE_ASSET), None)
    if sys.platform != "win32" or not asset:
        webbrowser.open(release.get("html_url") or RELEASES_PAGE)
        return t(lang, "upd_download_page", version=ltr(tag))
    if not WORK_LOCK.acquire(blocking=False):
        raise gr.Error(t(lang, "upd_busy"))
    error = install_exe_update(asset["browser_download_url"])
    if error:
        WORK_LOCK.release()
        raise gr.Error(t(lang, "upd_exe_failed", error=error))
    restart_app()  # keeps WORK_LOCK held until this process exits
    return t(lang, "upd_restarting", version=ltr(tag))


def install_update(lang):
    if sl.FROZEN:
        return install_release(lang)
    if not WORK_LOCK.acquire(blocking=False):  # never restart in the middle of making sounds
        raise gr.Error(t(lang, "upd_busy"))
    try:
        _, old, _ = git("rev-parse", "HEAD")
        code, out, err = git("pull", "--ff-only", timeout=300)
        if code != 0:
            raise gr.Error(t(lang, "upd_pull_failed", error=short(err or out)))
        _, new, _ = git("rev-parse", "HEAD")
        changed = set(git("diff", "--name-only", old, new)[1].splitlines())
        if "requirements.txt" in changed:
            r = subprocess.run([sys.executable, "-m", "pip", "install", "-r", "requirements.txt"], cwd=str(sl.ROOT),
                               capture_output=True, text=True, timeout=3600)
            if r.returncode != 0:
                raise gr.Error(t(lang, "upd_pip_failed", error=short(r.stderr or r.stdout)))
        if "skill/game-sound-list/SKILL.md" in changed and SKILL_SRC.is_file():
            SKILL_DEST.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(SKILL_SRC, SKILL_DEST)  # keep the Claude Code skill in step
    except Exception:
        WORK_LOCK.release()
        raise
    restart_app()  # keeps WORK_LOCK held until this process exits
    return t(lang, "upd_restarting", version=ltr(current_version()))


def restart_app() -> None:
    """Start the new version (it opens its own window) and end this one."""
    port = str(STATE["port"])
    if sl.FROZEN:
        def start():
            subprocess.Popen([sys.executable, "--restart", "--port", port], cwd=str(sl.ROOT))
    elif sys.platform == "win32":
        # "cmd /c call" (not plain start, which uses cmd /K) so the console closes when the app quits
        def start():
            subprocess.Popen(f'start "Game Sound Lab" /min cmd /c call "{sl.ROOT / "Game Sound Lab.cmd"}" '
                             f'--restart --port {port}', shell=True, cwd=str(sl.ROOT))
    else:
        def start():
            subprocess.Popen([sys.executable, str(sl.ROOT / "app.py"), "--restart", "--port", port], cwd=str(sl.ROOT))

    def go():
        try:
            start()
            time.sleep(1.0)
        finally:
            os._exit(0)
    threading.Timer(1.5, go).start()


# ---------------------------------------------------------------------------------------------
# Layout
# ---------------------------------------------------------------------------------------------

def game_md(project, lang) -> str:
    if not current_project(project):
        return ""
    game = sl.load_list(project, strict=False).get("game", {})
    lines = [t(lang, "game_line", name=game.get("name", project), date=ltr(game.get("scanned", "?")),
               genre=game.get("genre", ""))]
    if game.get("summary"):
        lines.append(game["summary"])
    if game.get("found"):
        lines.append(f"**{t(lang, 'found')}:**\n" + "\n".join(f"- {x}" for x in game["found"]))
    if game.get("style"):
        lines.append(f"**{t(lang, 'style_words')}:** {game['style']}")
    made = sl.load_made(project)
    lines.append(t(lang, "spent", credits=f"{made['spent_credits']:g}", usd=sl.usd(made["spent_credits"])))
    return "\n\n".join(lines)


def build_ui() -> gr.Blocks:
    i18n: list[tuple] = []  # (component, {property: locale key or function(lang)})

    def L(component, **props):
        i18n.append((component, props))
        return component

    prefs = load_prefs()
    ui0 = prefs["ui_language"]  # the page opens in the language and look chosen last time
    projects0 = sl.list_projects()
    last = sl.load_settings().get("last_project")
    project0 = last if last in projects0 else (projects0[0] if projects0 else None)
    mode0 = sl.current_mode()
    table0, ids0 = table_value(project0, "all", "all", "all", ui0)

    with gr.Blocks(title=APP_TITLE, analytics_enabled=False) as demo:
        ids_state = gr.State(ids0)
        selected = gr.State(None)
        armed = gr.State(False)

        with gr.Row(equal_height=False):
            with gr.Column(scale=5):
                L(gr.Markdown(title_md(ui0), elem_id="title"), value=title_md)
            with gr.Column(scale=4):
                with gr.Row():
                    ui_lang = gr.Dropdown([(TEXTS[c].get("_language_name", c), c) for c in UI_LANGUAGES],
                                          value=ui0, label=t(ui0, "ui_language"), scale=2)
                    L(ui_lang, label="ui_language")
                    appearance = L(gr.Radio(look_choices(ui0), value=prefs["appearance"], label=t(ui0, "appearance"),
                                            scale=3), label="appearance", choices=look_choices)
                with gr.Row():
                    update_btn = L(gr.Button(t(ui0, "check_updates"), size="sm"), value="check_updates")
                    install_btn = L(gr.Button(t(ui0, "install_update"), size="sm", variant="primary",
                                              interactive=False), value="install_update")
                update_md = gr.Markdown(t(ui0, "upd_version", version=ltr(current_version())), elem_id="update-md",
                                        line_breaks=True)

        with gr.Row(equal_height=False):
            with gr.Column(scale=4):
                with gr.Row():
                    project = L(gr.Dropdown(projects0, value=project0, label=t(ui0, "project_label"),
                                            info=t(ui0, "project_info"), scale=5), label="project_label", info="project_info")
                    refresh_btn = gr.Button("↻", scale=1, min_width=50, elem_id="refresh-btn")
                no_projects_md = L(gr.Markdown(t(ui0, "no_projects"), visible=not projects0), value="no_projects")
            with gr.Column(scale=5):
                mode = L(gr.Radio(mode_choices(ui0), value=mode0, label=t(ui0, "mode_label"), info=t(ui0, "mode_info")),
                         label="mode_label", info="mode_info", choices=mode_choices)
                mode_md = gr.Markdown(mode_text(mode0, ui0), elem_id="mode-md")

        with gr.Accordion(t(ui0, "about_game"), open=False) as about:
            about_md = gr.Markdown(game_md(project0, ui0))
        L(about, label="about_game")

        with gr.Row(equal_height=False):
            with gr.Column(scale=6):
                with gr.Row():
                    prio = L(gr.Dropdown(priority_choices(ui0), value="all", label=t(ui0, "filter_priority")),
                             label="filter_priority", choices=priority_choices)
                    show = L(gr.Dropdown(show_choices(ui0), value="all", label=t(ui0, "filter_show")),
                             label="filter_show", choices=show_choices)
                    section = L(gr.Dropdown(section_choices(project0, ui0), value="all", label=t(ui0, "filter_part")),
                                label="filter_part")
                table = L(gr.Dataframe(value=table0, interactive=False, wrap=True, max_height=560, elem_id="sound-table",
                                       column_widths=["21%", "35%", "10%", "15%", "8%", "11%"]),
                          headers=table_headers)
                make_all_btn = gr.Button(elem_id="make-all-btn", variant="primary")
                # shows the progress bar while the sounds are made, then what was made
                result_md = gr.Markdown(visible=False, min_height=72, elem_id="result-md")
            with gr.Column(scale=4):
                sound_md = gr.Markdown(t(ui0, "pick_a_sound"), elem_id="sound-md")
                with gr.Group(visible=False) as edit_group:
                    prompt = L(gr.Textbox(label=t(ui0, "prompt_label"), info=t(ui0, "prompt_info"), lines=4, max_lines=10),
                               label="prompt_label", info="prompt_info")
                    search = L(gr.Textbox(label=t(ui0, "search_label"), info=t(ui0, "search_info")),
                               label="search_label", info="search_info")
                    with gr.Row():
                        loop = L(gr.Checkbox(label=t(ui0, "loop_label")), label="loop_label")
                        bpm = L(gr.Number(label=t(ui0, "bpm_label"), precision=0, minimum=1, maximum=300), label="bpm_label")
                        key = L(gr.Dropdown(list(sl.SOUND_KEYS), value="Any", label=t(ui0, "key_label")), label="key_label")
                        seconds = L(gr.Number(label=t(ui0, "seconds_label"), minimum=1, maximum=360), label="seconds_label")
                    with gr.Row():
                        save_btn = L(gr.Button(t(ui0, "save_sound"), size="sm"), value="save_sound")
                        saved_md = gr.Markdown()
                make_btn = gr.Button(visible=False, variant="primary", elem_id="make-btn")
                job_md = gr.Markdown(visible=False, min_height=72, elem_id="job-md")  # progress, then the result
                with gr.Group(visible=False) as listen_group:
                    versions = L(gr.Radio(choices=[], label=t(ui0, "versions_label")), label="versions_label")
                    raw = L(gr.Checkbox(label=t(ui0, "hear_raw")), label="hear_raw")
                    audio = gr.Audio(type="filepath", interactive=False, show_label=False)
                    version_md = gr.Markdown(padding=True)
                    pick_btn = L(gr.Button(t(ui0, "pick"), variant="primary"), value="pick")

        with gr.Row():
            export_btn = L(gr.Button(t(ui0, "export")), value="export")
            roblox_btn = L(gr.Button(t(ui0, "roblox_btn"), variant="primary"), value="roblox_btn")
            open_final_btn = L(gr.Button(t(ui0, "open_final")), value="open_final")
            open_game_btn = L(gr.Button(t(ui0, "open_game_folder")), value="open_game_folder")
        export_md = gr.Markdown()
        roblox0 = roblox_panel(project0, ui0)
        roblox_html = gr.HTML(roblox0, elem_id="roblox-panel")
        roblox_seen = gr.State(None)  # what the box showed last: [file stamps, language, minute]
        roblox_timer = gr.Timer(3.0, active=bool(roblox0))

        kie0, fs0 = key_info(ui0)
        with gr.Accordion(t(ui0, "settings"), open=False) as settings:
            L(gr.Markdown(t(ui0, "data_folder", path=ltr(sl.DATA_DIR))),
              value=lambda lang: t(lang, "data_folder", path=ltr(sl.DATA_DIR)))
            L(gr.Markdown(t(ui0, "skill_help")), value="skill_help")
            with gr.Row():
                skill_md = gr.Markdown(skill_text(ui0))
                skill_btn = L(gr.Button(t(ui0, "skill_install"), scale=0), value="skill_install")
            L(gr.Markdown(t(ui0, "settings_help")), value="settings_help")
            with gr.Row():
                kie_key = L(gr.Textbox(label=t(ui0, "kie_key_label"), info=t(ui0, "kie_key_info"), type="password", scale=4),
                            label="kie_key_label", info="kie_key_info")
                kie_save = L(gr.Button(t(ui0, "save_key"), scale=1), value="save_key")
            kie_md = gr.Markdown(kie0)
            with gr.Row():
                fs_key = L(gr.Textbox(label=t(ui0, "fs_key_label"), info=t(ui0, "fs_key_info"), type="password", scale=4),
                           label="fs_key_label", info="fs_key_info")
                fs_save = L(gr.Button(t(ui0, "save_key"), scale=1), value="save_key")
            fs_md = gr.Markdown(fs0)
            L(gr.Markdown(t(ui0, "local_help")), value="local_help")
            with gr.Row():
                local_btn = L(gr.Button(t(ui0, "local_check"), scale=1), value="local_check")
                steps = L(gr.Slider(25, 200, value=int(sl.load_settings().get("local_steps") or 100), step=25,
                                    label=t(ui0, "steps_label"), info=t(ui0, "steps_info"), scale=3),
                          label="steps_label", info="steps_info")
            local_md = gr.Markdown()
        L(settings, label="settings")

        L(gr.Markdown(t(ui0, "footer")), value="footer")
        with gr.Row():
            quit_msg = gr.Markdown()
            quit_btn = L(gr.Button(t(ui0, "quit"), variant="stop", size="sm", scale=0), value="quit")

        # ---- events ----
        panel_out = [sound_md, edit_group, prompt, search, loop, bpm, key, seconds, make_btn, versions, audio,
                     version_md, listen_group]
        filters = [project, prio, show, section]
        # components the sound panel also updates get their new labels through the panel's own updates,
        # so no component appears twice in one event's outputs
        in_panel = {id(c) for c in panel_out}
        i18n_main = [(c, p) for c, p in i18n if id(c) not in in_panel]
        i18n_panel = {id(c): p for c, p in i18n if id(c) in in_panel}
        i18n_components = [c for c, _ in i18n_main]

        def labels(props, lang):
            return {prop: (spec(lang) if callable(spec) else t(lang, spec)) for prop, spec in props.items()}

        def apply_language(lang, look, proj, pr, sh, sec, sid, ver, rw, md):
            save_pref("ui_language", lang)
            updates = []
            for component, props in i18n_main:
                values = labels(props, lang)
                if component is appearance:
                    values["value"] = look  # keep the chosen look while the labels change
                if component is mode:
                    values["value"] = md
                if component is table:  # headers live inside the table value
                    values = {"value": table_value(proj, pr, sh, sec, lang)[0]}
                if component is section:
                    values["choices"] = section_choices(proj, lang)
                    values["value"] = sec
                if component in (prio, show):
                    values["value"] = pr if component is prio else sh
                updates.append(gr.update(**values))
            panel_updates = list(panel(proj, sid, lang, ver, rw))
            for i, component in enumerate(panel_out):
                if id(component) in i18n_panel and isinstance(panel_updates[i], dict):
                    panel_updates[i] = {**panel_updates[i], **labels(i18n_panel[id(component)], lang)}
            return (*updates, *panel_updates, mode_text(md, lang), game_md(proj, lang),
                    make_all_button(proj, pr, sh, sec, lang), *key_info(lang), skill_text(lang),
                    roblox_panel(proj, lang))

        ui_lang.change(apply_language, [ui_lang, appearance, project, prio, show, section, selected, versions, raw, mode],
                       [*i18n_components, *panel_out, mode_md, about_md, make_all_btn, kie_md, fs_md, skill_md,
                        roblox_html],
                       js="(l, ...rest) => { if (window.gslApplyLanguage) window.gslApplyLanguage(l); return [l, ...rest]; }")
        appearance.change(lambda look: save_pref("appearance", look), appearance, None,
                          js="(m) => { if (window.gslApplyTheme) window.gslApplyTheme(m); return m; }")

        def project_changed(proj, lang):
            save_pref("last_project", proj)
            note = ""
            if current_project(proj) and sl.load_made(proj)["pending"] and sl.kie_key():
                try:  # sounds KIE finished while the app was closed
                    got = sl.collect(proj, wait=0)
                    if got["made"]:
                        note = summary_text(got, lang)
                except sl.SoundLabError:
                    pass
            tbl, ids = table_value(proj, "all", "all", "all", lang)
            box = roblox_panel(proj, lang)
            return (gr.update(choices=section_choices(proj, lang), value="all"), gr.update(value="all"),
                    gr.update(value="all"), tbl, ids, None, False, game_md(proj, lang),
                    make_all_button(proj, "all", "all", "all", lang), gr.update(value=note, visible=bool(note)),
                    *panel(proj, None, lang), box, gr.Timer(active=bool(box)), None)

        project.change(project_changed, [project, ui_lang],
                       [section, prio, show, table, ids_state, selected, armed, about_md, make_all_btn, result_md, *panel_out,
                        roblox_html, roblox_timer, roblox_seen])

        def refresh(proj, lang):
            names = sl.list_projects()
            value = proj if proj in names else (names[0] if names else None)
            return gr.update(choices=names, value=value), gr.update(visible=not names)
        refresh_btn.click(refresh, [project, ui_lang], [project, no_projects_md])

        def filters_changed(proj, pr, sh, sec, lang):
            tbl, ids = table_value(proj, pr, sh, sec, lang)
            return tbl, ids, False, make_all_button(proj, pr, sh, sec, lang)
        for comp in (prio, show, section):
            comp.change(filters_changed, [*filters, ui_lang], [table, ids_state, armed, make_all_btn], show_progress="hidden")

        def mode_changed(md, proj, pr, sh, sec, sid, lang):
            save_pref("mode", md)
            tbl, ids = table_value(proj, pr, sh, sec, lang)
            return (mode_text(md, lang), tbl, ids, False, make_all_button(proj, pr, sh, sec, lang),
                    *panel(proj, sid, lang))
        mode.change(mode_changed, [mode, *filters, selected, ui_lang],
                    [mode_md, table, ids_state, armed, make_all_btn, *panel_out])

        def row_selected(ids, proj, lang, evt: gr.SelectData):
            row = evt.index[0] if isinstance(evt.index, (list, tuple)) else evt.index
            sid = ids[row] if isinstance(row, int) and 0 <= row < len(ids) else None
            # the last result belongs to the sound shown before (but leave a running job's progress alone)
            job = gr.skip() if WORK_LOCK.locked() else gr.update(value="", visible=False)
            return (sid, "", *panel(proj, sid, lang), job)
        table.select(row_selected, [ids_state, project, ui_lang], [selected, saved_md, *panel_out, job_md])

        versions.change(lambda proj, sid, ver, rw, lang: version_view(proj, sid, ver, rw, lang) if ver else (None, ""),
                        [project, selected, versions, raw, ui_lang], [audio, version_md], show_progress="hidden")
        raw.change(lambda proj, sid, ver, rw, lang: version_view(proj, sid, ver, rw, lang) if ver else (None, ""),
                   [project, selected, versions, raw, ui_lang], [audio, version_md], show_progress="hidden")
        pick_btn.click(pick_version, [project, selected, versions, prio, show, section, ui_lang],
                       [*panel_out, table, ids_state])
        save_btn.click(save_sound, [project, selected, prompt, search, loop, bpm, key, seconds, ui_lang], saved_md)
        # The progress bar needs a visible box: show it first, then make (Gradio draws no bar on a button)
        make_btn.click(lambda: gr.update(visible=True, value=""), None, job_md, show_progress="hidden").then(
            make_one, [project, selected, prompt, search, loop, bpm, key, seconds, prio, show, section, ui_lang],
            [*panel_out, table, ids_state, job_md, mode_md, make_all_btn], show_progress_on=[job_md])
        make_all_btn.click(lambda: gr.update(visible=True, value=""), None, result_md, show_progress="hidden").then(
            make_shown, [*filters, armed, ui_lang], [make_all_btn, armed, table, ids_state, result_md, mode_md],
            show_progress_on=[result_md])
        export_btn.click(export_picked, [project, ui_lang], export_md)
        roblox_btn.click(add_to_game, [*filters, ui_lang], [roblox_html, roblox_timer, roblox_seen, table, ids_state])
        roblox_timer.tick(roblox_tick, [*filters, ui_lang, roblox_seen], [roblox_html, table, ids_state, roblox_seen],
                          show_progress="hidden")
        open_final_btn.click(lambda proj: open_folder(proj, final=True), project, None)
        open_game_btn.click(lambda proj: open_folder(proj), project, None)

        def saved_key(name):
            def handler(value, md, lang):
                msg, cleared = save_key(name, value, lang)
                return (msg, cleared, mode_text(md, lang, fresh=True))
            return handler
        kie_save.click(saved_key("kie_api_key"), [kie_key, mode, ui_lang], [kie_md, kie_key, mode_md])
        fs_save.click(saved_key("freesound_api_key"), [fs_key, mode, ui_lang], [fs_md, fs_key, mode_md])
        local_btn.click(local_check_text, ui_lang, local_md)
        skill_btn.click(install_skill, ui_lang, skill_md)
        steps.release(lambda v: save_pref("local_steps", int(v)), steps, None)
        update_btn.click(check_updates, ui_lang, [update_md, install_btn])
        install_btn.click(install_update, ui_lang, update_md).success(None, None, None, js=RELOAD_JS)
        quit_btn.click(quit_app, ui_lang, quit_msg)

        def on_load(lang, proj):
            return (t(lang, "upd_version", version=ltr(current_version())), make_all_button(proj, "all", "all", "all", lang))
        demo.load(page_prefs, None, [ui_lang, appearance]).then(
            on_load, [ui_lang, project], [update_md, make_all_btn]).then(
            None, [ui_lang, appearance], None,
            js="(l, m) => { if (window.gslApplyLanguage) window.gslApplyLanguage(l); "
               "if (window.gslApplyTheme) window.gslApplyTheme(m); return [l, m]; }")
    return demo


# ---------------------------------------------------------------------------------------------
# Start-up
# ---------------------------------------------------------------------------------------------

def already_running(port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/config", timeout=1.5) as r:
            return APP_TITLE in r.read(500_000).decode("utf-8", "ignore")
    except Exception:
        return False


def port_free(port: int) -> bool:
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", port)) != 0


def open_window(url: str) -> None:
    """Open the app in an Edge app window (no tabs or address bar), else the default browser."""
    candidates = [shutil.which("msedge"),
                  os.path.expandvars(r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"),
                  os.path.expandvars(r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe")]
    edge = next((c for c in candidates if c and Path(c).is_file()), None)
    if edge:
        subprocess.Popen([edge, f"--app={url}", "--window-size=1440,980"])
    else:
        webbrowser.open(url)


def close_splash() -> None:
    """The built exe shows a splash picture while it unpacks; close it once the app is ready."""
    try:
        import pyi_splash
        pyi_splash.close()
    except Exception:
        pass


def run_window(url: str) -> bool:
    """The app's own window (pywebview: WebView2 on Windows, WebKit on macOS). Returns when it is closed;
    False if no window could be opened (then the browser is used)."""
    close_splash()
    try:
        import webview
        try:
            webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = True  # Freesound links etc. open in the browser
        except Exception:
            pass
        webview.create_window(APP_TITLE, url, width=1440, height=980, min_size=(1000, 680),
                              background_color="#0B0F19")
        webview.start(private_mode=False, storage_path=str(sl.settings_dir() / "window"))
        return True
    except Exception as exc:
        print(f"The app window couldn't open ({type(exc).__name__}: {exc}); using the browser instead.", flush=True)
        return False


def self_test(target: str, port: int) -> int:
    """Checks the built app without a window: the sound engine (synth, FFmpeg, cleaning, checking) and
    the window's server. Writes the result to FILE (or prints it with '-'); exit code 0 = all good."""
    lines, ok = [], True
    try:
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            raw, clean = Path(tmp) / "test.wav", Path(tmp) / "test.ogg"
            sl.encode(sl.render_synth("chime"), raw)
            sl.clean_file(raw, clean, "sfx")
            check = sl.check_file(clean, "sfx")
            lines.append(f"sound engine: {sl.describe_check(check)} (ffmpeg: {sl.tool()})")
            ok = ok and not check["notes"]
    except Exception as exc:
        ok = False
        lines.append(f"sound engine FAILED: {type(exc).__name__}: {exc}")
    try:
        while not port_free(port):
            port += 1
        demo = build_ui()
        demo.queue()
        demo.launch(server_name="127.0.0.1", server_port=port, prevent_thread_lock=True, quiet=True,
                    footer_links=[], theme=THEME, css=CSS, head=HEAD)
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/config", timeout=60) as r:
            page_ok = APP_TITLE in r.read(5_000_000).decode("utf-8", "ignore")
        lines.append(f"window server on port {port}: {'ok' if page_ok else 'FAILED'}")
        ok = ok and page_ok
    except Exception as exc:
        ok = False
        lines.append(f"window server FAILED: {type(exc).__name__}: {exc}")
    lines.append(f"Game Sound Lab {VERSION} self-test: {'OK' if ok else 'FAILED'}")
    text = "\n".join(lines)
    if target == "-":
        print(text, flush=True)
    else:
        Path(target).write_text(text + "\n", encoding="utf-8")
    os._exit(0 if ok else 1)


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    import logging
    # Windows prints a harmless "connection forcibly closed" traceback when a page disconnects
    logging.getLogger("asyncio").setLevel(logging.CRITICAL)
    ap = argparse.ArgumentParser(description="Game Sound Lab app")
    ap.add_argument("--port", type=int, default=DEFAULT_PORT)
    ap.add_argument("--no-window", action="store_true", help="don't open the app window")
    ap.add_argument("--restart", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--self-test", nargs="?", const="-", metavar="FILE", help=argparse.SUPPRESS)
    args = ap.parse_args()

    port = args.port
    if args.self_test:
        close_splash()
        return self_test(args.self_test, port + 100)
    if args.restart:  # after an update: wait for the old instance to let go of the port
        deadline = time.time() + 30
        while not port_free(port) and time.time() < deadline:
            time.sleep(0.5)
    elif already_running(port):
        print("Game Sound Lab is already running - opening another window.", flush=True)
        url = f"http://127.0.0.1:{port}/"
        if not args.no_window and not run_window(url):
            open_window(url)
        return 0
    while not port_free(port):
        port += 1
    STATE["port"] = port
    url = f"http://127.0.0.1:{port}/"

    sl.PROJECTS_DIR.mkdir(parents=True, exist_ok=True)
    demo = build_ui()
    demo.queue(default_concurrency_limit=1)
    demo.launch(server_name="127.0.0.1", server_port=port, inbrowser=False,
                prevent_thread_lock=True, show_error=True, quiet=True, footer_links=[],
                allowed_paths=[str(sl.PROJECTS_DIR)],
                favicon_path=str(ICON_PNG) if ICON_PNG.is_file() else None,
                theme=THEME, css=CSS, head=HEAD)
    print(f"Game Sound Lab {current_version()} is running at {url}", flush=True)
    print("Closing the app window (or pressing Quit) stops it.", flush=True)
    if not args.no_window:
        if run_window(url):
            os._exit(0)  # the window was closed: quit
        open_window(url)
    close_splash()
    demo.block_thread()
    return 0


if __name__ == "__main__":
    sys.exit(main())
