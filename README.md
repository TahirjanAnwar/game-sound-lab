# Game Sound Lab

Sounds and music made for **your** game. Claude Code scans your game in Roblox Studio and writes a
**sound list**: every sound effect, background sound and music piece the game needs, with a ready prompt
for each. Game Sound Lab then makes the sounds, **cleans** them so they are game-ready, and lets you listen
and pick. Claude Code then uploads the picked ones to Roblox and puts them into your game.

The app's menus come in English, ئۇيغۇرچە (Uyghur), Türkçe, العربية and Nederlands.

## Download

Get the newest version from [Releases](https://github.com/TahirjanAnwar/game-sound-lab/releases/latest).
No Python or FFmpeg needed:

- **Windows 10 and 11:** `GameSoundLab.exe`. Put it where you like and double-click it. The first time, Windows may
  say **"Windows protected your PC"**: click **More info**, then **Run anyway**. Windows says this about programs
  that aren't signed with a paid certificate.
- **Mac with Apple Silicon** (M1 and newer, macOS 12+): `GameSoundLab-mac-AppleSilicon.dmg`
- **Mac with Intel** (macOS 10.15+): `GameSoundLab-mac-Intel.dmg`

  Open the .dmg and drag **Game Sound Lab** into Applications. The first time, macOS says it can't check the app,
  because it isn't signed with a paid Apple account:
  - macOS 10.15 to 14: in Applications, right-click (or Control-click) **Game Sound Lab**, choose **Open**, then **Open**.
  - macOS 15 and newer: open it once, then go to **System Settings → Privacy & Security** and click **Open Anyway**.

The **⟳ Check for updates** button in the app finds new versions. On Windows it downloads and installs them
itself; on a Mac it opens the download page.

## 1. Make a sound list (Claude Code)

You need [Claude Code](https://claude.com/claude-code) with the Roblox Studio connection (Roblox Studio →
Assistant → MCP server on).

1. In Game Sound Lab, open **Settings** and press **Install the Claude Code skill** (once).
2. Open your game in Roblox Studio.
3. Tell Claude Code: **make a sound list for my game**.

Claude only reads the game, changes nothing, and saves the list in
`Documents\Game Sound Lab\projects\<game>\soundlist.json`. An example is in
[`examples/sample-obby`](examples/sample-obby/soundlist.json).

## 2. Make, listen, pick (the app)

1. **Game**: choose the game at the top left (press ↻ after Claude made a new list).
2. **How to make sounds**: choose Paid, Free or Local (see below).
3. Use **Priority / Show / Part** to filter the list. Click a sound to see it on the right.
4. Change the **prompt** if you like, then press **Make**. Or press the big button under the list to
   make every sound shown that isn't made yet. In Paid mode the first press shows the price, and the
   second press pays. A bar shows how far it is: the percentage, which sound, and in Local mode also the
   version, the step (for example *step 45 of 100*) and about how much time is left.
5. Listen to the **versions**. "Hear it before cleaning" plays the raw file.
6. Press **⭐ Pick this version** for the one you like.
7. Press **🎮 Add to game** to let Claude Code put the picked sounds into your game (next part).
   Or press **📦 Save the picked sounds**: they are copied to `projects\<game>\final\` with readable
   names, plus `sounds.json`, and you upload them yourself in Roblox Studio (Asset Manager → Import).

Top right: **Language**, **Appearance** (Dark, Light, System) and **Check for updates**. Closing the
window quits the app.

## 3. Add the sounds to your game (Claude Code)

1. In the app, press **🎮 Add to game** (the source version can also run `soundlab.cmd roblox <game>`).
2. With your game open in Roblox Studio, tell Claude Code: **add the sounds to my game**.
3. The first time, Roblox Studio needs your OK: in the Assistant's settings, under **MCP Permissions**,
   allow the Open Cloud permissions `asset:read` and `asset:write`, and the folder
   `Documents\Game Sound Lab`. Claude tells you when it needs this.

Claude then:
- uploads the picked version of each sound to your Roblox account (for a group game: to the group);
- puts one `Sound` per sound in `SoundService.GameSoundLab` (change a sound's **Volume** there) and a small
  helper, `ReplicatedStorage.GameSoundLab`, that the game's scripts use: `Sounds.play("PLY-01", part)`;
- makes each sound play at its moment: replaced sounds get the new id where the old one was, new sounds
  get one line in the script where their event happens;
- presses Play for a short test and checks for errors.

The app's 🎮 box shows two bars while Claude works: **Uploaded to Roblox** and **In the game**, for
example *12 of 40 · 30%*. In the list, picked sounds show ⬆️ when uploaded and 🎮 when they are in the
game. Claude doesn't publish the game: test it in Studio (Play), then publish it yourself
(File → Publish to Roblox). Each change is one step you can undo in Studio (Ctrl+Z). If you pick another
version later, ask Claude again: only changed sounds are uploaded again.

## The three modes

| Mode | What makes the sounds | Cost | Needs |
|---|---|---|---|
| **💳 Paid** | [KIE](https://kie.ai): Suno Sounds (effects, ambience, loops) and Suno music | about $0.01 per sound effect, $0.06 per music track (2 versions each) | a KIE API key (Settings, or `KIE_API_KEY`) |
| **🆓 Free** | Built-in synth (menu sounds) + free **CC0** sounds found on [Freesound](https://freesound.org) | free | a free Freesound API key (freesound.org/apiv2/apply) |
| **💻 Local** | [Stable Audio Open 1.0](https://huggingface.co/stabilityai/stable-audio-open-1.0) on your NVIDIA GPU | free | the source version on Windows (see below) |

- **Paid** gives the best quality and is the only good way to get music. A whole game (about 70
  sounds) costs around $3.
- **Free** uses only CC0 sounds: fine for games that earn money, no credit needed. Fitting music is
  hard to find this way. Change a sound's **search words** if the result doesn't fit.
- **Local**: Stable Audio Open is free for games while your yearly revenue is under $1 million
  (Stability AI Community License). It needs about 8 GB of downloads and an NVIDIA GPU with 8 GB, so it
  is only in the source version for now. On a GTX 1070 one version takes about 40 s for a sound effect,
  1-1.5 minutes for a loop and 4 minutes for music; newer cards are faster. If your game earns money,
  [register with Stability AI](https://stability.ai/community-license) (free). Local mode is **Powered by
  Stability AI**: Stable Audio Open 1.0 is licensed under the
  [Stability AI Community License](https://stability.ai/community-license-agreement), Copyright © Stability
  AI Ltd. All Rights Reserved.

Menu sounds marked *Synth* are always made by the built-in synth, in every mode, for free.

## What "cleaning" does

AI sounds don't come game-ready: effects arrive as 2-second files with silence before and after, loops
start with a gap, and music is mastered very loud. Cleaning fixes every version:

| Kind | Cleaned to |
|---|---|
| Sound effect | silence cut at both ends, tiny fades, **mono** (Roblox can place it in 3D), peak -1.5 dB |
| Short music | silence cut, stereo, peak -1.5 dB |
| Loop | silence cut, the last second crossfaded into the first so it loops without a gap or click, -24 LUFS |
| Music | end silence cut, stereo, -18 LUFS (quieter than effects) |

Everything is saved as **.ogg** (Vorbis, 48 kHz), which Roblox loops without gaps. The raw file is kept
next to it. Each version shows its length, when it starts, its loudness and peak, and a warning if
something is off.

## Where things are saved

| What | Where |
|---|---|
| Your games: `soundlist.json`, `made.json`, `raw\`, `clean\`, `final\` | `Documents\Game Sound Lab\projects\<game>\` (all versions of the app and Claude Code use this) |
| Adding to the game: `roblox-plan.json` (what to upload), `roblox-log.txt` (one line per step Claude did) | the same game folder |
| Settings and keys (built app) | `%APPDATA%\Game Sound Lab\settings.json`, on a Mac `~/Library/Application Support/Game Sound Lab/` |
| Settings and keys (source version) | `settings.json` in the app folder (never uploaded) |

## The source version (Windows)

For Local mode, the command line, or to change the app:

1. Install Python 3.12, then download or `git clone` this repository.
2. Double-click **setup.cmd**: it installs the app, the Claude Code skill and a desktop shortcut.
3. Optional, for Local mode: **setup-local.cmd** (PyTorch for NVIDIA cards incl. GTX 10-series, about 8 GB
   with the model, and a free Hugging Face account to accept Stable Audio Open's licence). It asks for a
   Hugging Face token. **Without a token**: accept the licence, then download the model in your browser from
   [its files page](https://huggingface.co/stabilityai/stable-audio-open-1.0/tree/main) into
   `models\stable-audio-open-1.0\`: `model_index.json` plus the folders `projection_model`, `scheduler`,
   `text_encoder`, `tokenizer`, `transformer` and `vae` with the files in them (14 files, 5.3 GB; the big
   `model.ckpt` and `model.safetensors` at the top are not needed). setup-local.cmd then skips the login.

The source version updates itself with git from the same **Check for updates** button.

Command line (`soundlab.cmd`):

```
soundlab.cmd projects
soundlab.cmd validate my-game
soundlab.cmd status my-game
soundlab.cmd mode free                      (or paid / local)
soundlab.cmd cost my-game --priority must
soundlab.cmd make my-game --priority must   (asks before spending; --yes to skip)
soundlab.cmd make my-game --ids PLY-01,PLY-02
soundlab.cmd collect my-game                (fetch KIE sounds after a time-out)
soundlab.cmd pick my-game PLY-01 2
soundlab.cmd export my-game
soundlab.cmd roblox my-game                 (plan for Claude Code + how far adding to the game is)
soundlab.cmd import my-game PLY-01 "C:\path\my-sound.wav"
soundlab.cmd balance
soundlab.cmd local-check
```

Building the downloads: `.venv\Scripts\python.exe -m PyInstaller gamesoundlab.spec --noconfirm` makes
`dist\GameSoundLab.exe`; `tools/build_mac.sh arm64|x86_64` makes the Mac .dmg. GitHub builds all three for
every release (`.github/workflows/build.yml`).

## Rights and Roblox limits

You must have the rights to every sound you upload to Roblox. What each mode gives you (as of November
2026; not legal advice):

| Mode | Use in a game that earns money? |
|---|---|
| 🆓 Free, synth | Yes: the app makes these sounds itself. |
| 🆓 Free, Freesound | Yes: only CC0 sounds are used, no credit needed. |
| 💻 Local, Stable Audio Open | Yes while your yearly revenue is under $1 million: you own what you make, but commercial users must [register with Stability AI](https://stability.ai/community-license) (free). |
| 💳 Paid, Suno through KIE | Unclear: Suno gives commercial rights only to its own Pro/Premier subscribers, and KIE's terms don't say who owns what you make. |

- Don't use MusicGen or AudioGen models for a paid game: their licence is non-commercial.
- Roblox: up to 2,000 audio uploads per 30 days (ID-verified, 100 if not), each up to 7 minutes, 20 MB
  and 48 kHz. New audio is private: your own games can play it; for a group game Claude uploads it to the
  group or gives the game permission.

## Troubleshooting

- **Paid: "Not enough KIE credits"**: top up at kie.ai. Nothing is spent when this message shows.
- **A sound stays "⏳"**: KIE is still making it. Open the game again later (or `soundlab.cmd collect`).
- **The window doesn't open on Windows**: Game Sound Lab uses Microsoft Edge WebView2, which comes with
  Windows 10 and 11. Without it the app opens in your web browser instead.
- **Add to game: Claude says a permission is missing**: in Roblox Studio open the Assistant's settings →
  MCP Permissions and allow `asset:read`, `asset:write` and the folder `Documents\Game Sound Lab`.
- **A new sound is silent in the game**: Roblox checks new audio first; wait a few minutes. If it stays
  silent, look for it in the Creator Dashboard (Development Items → Audio).
- **Local: "Not enough GPU memory"**: close other programs that use the GPU.
- **Local: "Could not load Stable Audio Open"**: accept the licence at
  huggingface.co/stabilityai/stable-audio-open-1.0, then run `setup-local.cmd` again (or check that all 14
  model files are in `models\stable-audio-open-1.0\`).

## License

MIT (see [LICENSE](LICENSE)). Sounds you make belong to the terms of the service or model that made them.
