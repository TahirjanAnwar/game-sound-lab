---
name: game-sound-list
description: Scan a game that is open in Roblox Studio (read-only, through the Roblox Studio MCP tools) and write its sound list for the Game Sound Lab app - every sound effect, ambience and music cue the game needs, each with an AI prompt, search words, priority, status (new / replace / reuse / keep) and where it plays. Use it when the user says "make a sound list for my game", "scan my game for sounds", "what sounds / music does my game need", "sounds for my Roblox game", "update the sound list", or wants Game Sound Lab to make sounds for a game. Also use it to make the sounds from that list with Game Sound Lab's command line (source version) after the user agrees to the cost.
---

# game-sound-list: Roblox game -> sound list -> game-ready sounds

Claude scans the game and writes `soundlist.json`. The **Game Sound Lab** app
(https://github.com/TahirjanAnwar/game-sound-lab) then makes every sound, cleans it so it is game-ready,
lets the user listen and pick, and saves the picked ones for Roblox.

| Path | What it is |
|---|---|
| `DOCS\Game Sound Lab\projects\<game>\soundlist.json` | The list this skill writes. `DOCS` = the user's Documents folder (on Windows ask the system: `[Environment]::GetFolderPath('MyDocuments')`, it may be inside OneDrive). `<game>` = slug of the game's name, e.g. `lava-tower-obby` |
| `...\projects\<game>\made.json`, `raw\`, `clean\`, `final\` | Written by the app. Never edit or delete them |
| `GAME_SOUND_LAB_HOME` | If this environment variable is set, it replaces `DOCS\Game Sound Lab` |
| Game Sound Lab app | The user's window app: `GameSoundLab.exe`, `Game Sound Lab.app`, or the source version's desktop shortcut |
| `soundlab.cmd` | Command line, only in the source version (a git copy of the repo): `validate`, `status`, `cost`, `make`, `collect`, `pick`, `export`, `mode`, `balance` |

Paths may have spaces (and apostrophes): always quote them.

## Ground rules (and why)
- **Studio stays read-only.** Use list/search/read/inspect tools and read-only `execute_luau`. Never
  edit scripts, insert or delete instances, start Play or save the place: this skill only listens.
- **Confirm the game.** Call `list_roblox_studios` first (the studio_id changes on every reconnect).
  If several places are open, or the open place is not the game the user named, ask which one.
  If Studio disconnects mid-scan, ask the user to reopen the place, then list the studios again.
- **Money.** Paid mode spends the user's KIE credits. Always show the price first and get a clear yes
  before making anything in Paid mode. Free and Local modes cost nothing.
- **Short, simple English** when you report: many users are not native English speakers.

## 1. Scan (read-only)
Look at, and note:
1. **Structure**: top-level children of Workspace (maps, lobby, models), ReplicatedStorage,
   ServerScriptService, StarterGui, StarterPlayer, SoundService, with descendant counts. Read every
   README script/StringValue in the maps.
2. **Game type and flow**: config modules (round times, modes, maps), the main loop (states such as
   Waiting / Intermission / Starting / Round / Ending), win and lose messages, death and spectate.
3. **Characters, abilities, items**: the modules that list them and the server handlers that run
   them. Each ability or item usually needs its own sound.
4. **Maps and moods**: names, size, lighting (day / night, fog, atmosphere), zones (inside / outside,
   water), props that should make noise (lamps, machines, swings, alarms).
5. **Existing sounds**: every `Sound` object (path, SoundId, Volume, Looped), every `rbxassetid://`
   and `rbxasset://sounds/` string in scripts, SoundService groups, volume settings.
6. **Silent events**: handlers and events that play nothing (search each handler for Sound/playSound).
7. **UI**: ScreenGuis and buttons, shop, ability bar, countdowns, settings menu.
8. **Floors**: if every floor is Plastic, footsteps can't follow the material; suggest one set of
   footsteps per character instead.

Read-only Luau that works (`execute_luau`, datamodel "Edit"):
```lua
-- every Sound object and every sound id in the game's own scripts
local out = {}
for _, sn in ipairs({"Workspace","ReplicatedStorage","ServerScriptService","StarterGui","StarterPlayer","SoundService"}) do
  for _, d in ipairs(game:GetService(sn):GetDescendants()) do
    if d:IsA("Sound") then
      table.insert(out, d:GetFullName() .. " | " .. d.SoundId .. (d.Looped and " (loop)" or ""))
    elseif d:IsA("LuaSourceContainer") then
      local ok, src = pcall(function() return d.Source end)
      if ok then for id in src:gmatch("rbxasse?t?i?d?://[%w_/%.]+") do table.insert(out, d.Name .. ": " .. id) end end
    end
  end
  task.wait()
end
return table.concat(out, "\n")
```
Some properties can't be read from `execute_luau` (e.g. `Lighting.Technology`): leave them out. Big
loops need a `task.wait()` every few thousand instances so Studio doesn't freeze.

## 2. Decide the sounds
Always think through: **music per game state** (lobby, round per map, tension or chase, last 30 s,
win, lose, death), **UI** (click, buy, can't buy, equip, ability ready, countdown), **player** (hurt,
death, out of breath, footsteps), **ambience** per map or zone, and **every ability, item and event**.

Genre checklists to start from:
- Obby: jump, land, checkpoint, stage complete, fall / lava death, respawn, moving platform, finish.
- Tycoon / simulator: collect, cash, buy, upgrade, rebirth, pet hatch, rare drop, machine hum, level up.
- Horror / asymmetric: chase music per killer, terror-radius heartbeat, killer intro stings, jumpscare,
  hits, stuns, doors, creaks, drones, win / lose stings.
- Tag / chase: tagged, tagger chosen, countdown, chase music, freeze / unfreeze, round end.
- Fighting / PvP: swing, hit, block, parry, critical, KO, respawn, kill streak.
- Racing: engine loop, boost, drift, crash, countdown, lap, finish.
- Tower defense / RPG: place, upgrade, wave start, boss, coin, quest done, level up, menu open.

Status: `new` (silent now), `replace` (wrong or shared sound), `reuse` (the game already has a fitting
sound elsewhere: put its id in `asset`), `keep` (already fine). Priority: `must` (core feedback or
mood), `should`, `nice`.

## 3. Write `soundlist.json`
```json
{
  "format": "game-sound-lab/1",
  "game": {"name": "...", "place_id": 0, "scanned": "YYYY-MM-DD", "genre": "...",
           "summary": "2-4 plain sentences", "style": "5-8 style words for the whole game",
           "found": ["the most important findings, one short sentence each"]},
  "sections": [{"id": "music", "name": "Music"}, {"id": "player", "name": "Player"}, {"id": "menus", "name": "Menus"}],
  "sounds": [
    {"id": "PLY-01", "section": "player", "name": "Jump", "when": "Every jump. Roblox's default jump plays now.",
     "trigger": "StarterPlayerScripts.Movement", "engine": "suno-sounds", "kind": "sfx", "length": "0.3 s",
     "priority": "must", "status": "replace", "search": "cartoon jump boing",
     "prompt": "Short cartoony jump sound, a soft springy boing, about 0.3 seconds. Single sound effect, no music."}
  ]
}
```
A full example (17 sounds): `examples/sample-obby/soundlist.json` in the repository.

Fields: `engine` = `suno-sounds` (effects, ambience, loops, short stings up to ~20 s), `suno-music`
(music), `synth` (menu blips; set `synth` to click, beep, ding, chime, error, sparkle, whoosh-up or
whoosh-down), or `reuse` / `keep` / `effect` (Roblox effect, no file) / `voice` (record a voice).
`kind` = `sfx` (mono, 3D), `sting` (short music), `loop` (seamless), `music`. Optional: `loop`,
`bpm` (1-300), `key` (e.g. `Am`, `C#`), `seconds` (music length 10-360), `asset`, `note`, `trigger`.
The engine named is the Paid one; in Free mode the app searches Freesound with `search`, in Local mode
it uses the `prompt` on the GPU. Synth stays synth.

Prompt rules:
- English, concrete, short. Say the length ("about 0.4 seconds").
- `suno-sounds`: 500 characters max. End effects with "Single sound effect, no music." and ambience
  with "Ambience only, no music.". Loops: `"loop": true`, `"kind": "loop"`, "seamless loop" in the prompt.
- `suno-music`: 1000 characters max, instrumental, give BPM and key, end with "No vocals.".
- Same key and tempo family across a character's or a map's music; put the game's style words into
  each prompt.
- `search`: 2-4 English words for Freesound ("sword swing whoosh"), no style words.
- One entry per file: per-character sounds get their own ids (`FTS-BRUTE`, `FTS-SHADE`).
- Ids: letters, digits, `-`, `_` (prefixes like MUS, AMB, UI, PLY plus game-specific ones).

Updating an existing list: keep every id that already exists (made.json points to them), change a
prompt only when asked, add new sounds with new ids, never delete an id that has versions.

Check the list: in the source version run `soundlab.cmd validate <game>` (it must say "The sound list
is fine."). Otherwise check it by hand against the rules above: valid JSON, unique ids, every
`suno-*` sound has a prompt within its limit, every synth sound names a preset.

## 4. Report
Short and simple: what the game is, the biggest findings (silent events, no music...), how many sounds
(must / should / nice), a price estimate for Paid mode (about $0.0125 per sound effect request and $0.06
per music request, each giving 2 versions; Free and Local are free), and the next step: open
**Game Sound Lab**, press ↻, choose the game and the mode, press Make. Offer to publish the list as a
page if the user wants to read it comfortably.

## 5. Making sounds from Claude Code (source version only, only when asked)
- `soundlab.cmd mode` shows the mode; `soundlab.cmd mode free|paid|local` changes it.
- `soundlab.cmd cost <game> --priority must` -> tell the user the price -> after a clear yes:
  `soundlab.cmd make <game> --priority must --yes`. Each Paid request gives 2 versions.
- KIE keeps finished files 14 days: if `make` times out, `soundlab.cmd collect <game>` fetches them.
- Local mode needs `setup-local.cmd` once and a free GPU (close other programs that use it).
- The user listens and picks in the app (or `soundlab.cmd pick <game> <ID> <version>`), then
  `soundlab.cmd export <game>` copies the picked sounds to `final\` with `sounds.json`.
- Uploading to Roblox and placing sounds in the game is not automatic yet: the user imports the
  `final\` files in Studio (Asset Manager -> Import). Roblox allows 2,000 audio uploads per 30 days
  (ID-verified), each up to 7 minutes and 48 kHz.
