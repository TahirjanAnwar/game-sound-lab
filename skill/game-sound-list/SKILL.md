---
name: game-sound-list
description: Scan a game that is open in Roblox Studio (read-only, through the Roblox Studio MCP tools) and write its sound list for the Game Sound Lab app - every sound effect, ambience and music cue the game needs, each with an AI prompt, search words, priority, status (new / replace / reuse / keep) and where it plays. Use it when the user says "make a sound list for my game", "scan my game for sounds", "what sounds / music does my game need", "sounds for my Roblox game", "update the sound list", or wants Game Sound Lab to make sounds for a game. Also use it to make the sounds from that list with Game Sound Lab's command line (source version) after the user agrees to the cost, and to add the picked sounds to the game ("add the sounds to my game", "upload the sounds to Roblox", "put the sounds in my game"): upload them through Roblox Studio and make the game play them.
---

# game-sound-list: Roblox game -> sound list -> game-ready sounds

Claude scans the game and writes `soundlist.json`. The **Game Sound Lab** app
(https://github.com/TahirjanAnwar/game-sound-lab) then makes every sound, cleans it so it is game-ready,
lets the user listen and pick, and saves the picked ones for Roblox.

| Path | What it is |
|---|---|
| `DOCS\Game Sound Lab\projects\<game>\soundlist.json` | The list this skill writes. `DOCS` = the user's Documents folder (on Windows ask the system: `[Environment]::GetFolderPath('MyDocuments')`, it may be inside OneDrive). `<game>` = slug of the game's name, e.g. `lava-tower-obby` |
| `...\projects\<game>\made.json`, `raw\`, `clean\`, `final\` | Written by the app. Never edit or delete them |
| `...\projects\<game>\roblox-plan.json` | Written by the app's **🎮 Add to game** button or `soundlab.cmd roblox <game>`: what to upload and place (section 6) |
| `...\projects\<game>\roblox-log.txt` | You add one line per step while adding sounds to the game; the app shows it as progress bars |
| `GAME_SOUND_LAB_HOME` | If this environment variable is set, it replaces `DOCS\Game Sound Lab` |
| Game Sound Lab app | The user's window app: `GameSoundLab.exe`, `Game Sound Lab.app`, or the source version's desktop shortcut |
| `soundlab.cmd` | Command line, only in the source version (a git copy of the repo): `validate`, `status`, `cost`, `make`, `collect`, `pick`, `export`, `roblox`, `mode`, `balance` |

Paths may have spaces (and apostrophes): always quote them.

## Ground rules (and why)
- **Scanning is read-only.** Sections 1-5 use list/search/read/inspect tools and read-only `execute_luau`.
  Never edit scripts, insert or delete instances, start Play or save the place there: scanning only listens.
  Only section 6 changes the game, and only when the user asked for it ("add the sounds to my game").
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
**Game Sound Lab**, press ↻, choose the game and the mode, press Make, listen and pick (⭐). When the
sounds are picked, the user can say "add the sounds to my game" (section 6). Offer to publish the list
as a page if the user wants to read it comfortably.

## 5. Making sounds from Claude Code (source version only, only when asked)
- `soundlab.cmd mode` shows the mode; `soundlab.cmd mode free|paid|local` changes it.
- `soundlab.cmd cost <game> --priority must` -> tell the user the price -> after a clear yes:
  `soundlab.cmd make <game> --priority must --yes`. Each Paid request gives 2 versions.
- KIE keeps finished files 14 days: if `make` times out, `soundlab.cmd collect <game>` fetches them.
- Local mode needs `setup-local.cmd` once and a free GPU (close other programs that use it).
- The user listens and picks in the app (or `soundlab.cmd pick <game> <ID> <version>`), then
  `soundlab.cmd export <game>` copies the picked sounds to `final\` with `sounds.json`.
- Progress: `make` prints a line per piece of work with the percentage done and the time left.
  Tell the user how far it is when a long Local job runs (Local: about 40 s per effect version on a
  GTX 1070, 1-1.5 min per loop, 4 min per music version).

## 6. Add the sounds to the game (only when the user asks)
The user says "add the sounds to my game". You upload the **picked** version of each sound to Roblox and
make the game play it. The app's 🎮 box shows the progress from the log you write.

### Before you start
1. **Plan.** Source version: run `soundlab.cmd roblox <game>`. Built app: ask the user to press
   **🎮 Add to game** in the app. Both write `projects\<game>\roblox-plan.json`; read it. Each entry has
   `id`, `version`, `state` (`to_upload`, `failed`, `uploaded`, `in_game`), `asset_id`, `file` (absolute path),
   `displayName`, `description`, `kind`, `looped`, `volume`, `status`, `when`, `trigger`, `old_asset`, `placed_at`;
   `log` is the log file. No picked sounds: tell the user to pick a version (⭐) in the app first.
2. **Studio.** `list_roblox_studios`: the open place must be the plan's `game.place_id`, in Edit mode. Read
   the owner with read-only `execute_luau`:
   `return string.format("owner %s %d, game %d, Studio user %d", game.CreatorType.Name, game.CreatorId, game.GameId, game:GetService("StudioService"):GetUserId())`
   - User game, opened by its owner: upload with `"creator": {"userId": "<CreatorId>"}`. The game can play
     the owner's audio at once.
   - Group game: upload with `"creator": {"groupId": "<CreatorId>"}`. If Roblox refuses that, upload as the
     Studio user and give the game permission (below).
   - Someone else's game (the Studio user isn't the owner): upload as the Studio user and give the game
     permission (below).
3. **Tell the user** in one line how many sounds you will upload. Each counts toward Roblox's audio limit
   (2,000 per 30 days for ID-verified accounts, 100 otherwise).

### Upload (sounds whose `state` is `to_upload` or `failed`)
One `open_cloud_invoke` per sound:
```
method: POST    endpoint: /assets/v1/assets    scopes: ["asset:read", "asset:write"]
body:  {"request": {"assetType": "Audio", "displayName": "<displayName>", "description": "<description>",
                    "creationContext": {"creator": {"userId": "<id>"}}}}
files: [{"name": "fileContent", "path": "<file>", "contentType": "audio/ogg"}]
```
It answers with an operation: `GET /assets/v1/operations/<operationId>` (same scopes) until `"done": true`;
the new id is `response.assetId`; a failure has `error.message`. Send a few uploads, then read their operations.
- **Log every result** by adding lines to the plan's `log` file (PowerShell
  `Add-Content -LiteralPath '<log>' -Value 'uploaded PLY-01 2 123456789'`, or bash `printf '%s\n' '...' >> '<log>'`):
  `uploaded <ID> <version> <assetId>` or `failed <ID> <version> <short reason>`. Write after every 3-5 sounds,
  so the app's bar moves. Also tell the user in chat: "Uploaded 12 of 40 (30%)".
- **Permission refused** (a scope, or the file's folder): stop and ask the user to allow it once in Roblox Studio:
  the Assistant's settings -> MCP Permissions -> Open Cloud `asset:read` and `asset:write`, and the folder
  `DOCS\Game Sound Lab`. Wait for them, then go on. Never try to work around it.
- Too many requests (429): wait a few seconds, then go on. A name refused by moderation: try once more with
  `displayName` = the id.

### Put them into the game (Edit mode)
Make each batch one undoable step, so the user can press Ctrl+Z in Studio:
```lua
local CHS = game:GetService("ChangeHistoryService")
local rec = CHS:TryBeginRecording("Game Sound Lab: add sounds")
-- ... the changes ...
if rec then CHS:FinishRecording(rec, Enum.FinishRecordingOperation.Commit) end
```
1. **Sound folder** `SoundService.GameSoundLab` (make it if missing): one `Sound` per uploaded sound, Name = the
   id, `SoundId = "rbxassetid://<assetId>"`, `Looped` = the plan's `looped`, `Volume` = 0.5, attributes `Title`
   (the name) and `When`. A sound that is there already only gets the new SoundId.
2. **Helper** ModuleScript `ReplicatedStorage.GameSoundLab`, made once with exactly this code:
   ```lua
   -- Game Sound Lab: plays the game's sounds by their id. The sounds are in SoundService.GameSoundLab.
   --   local Sounds = require(game:GetService("ReplicatedStorage"):WaitForChild("GameSoundLab"))
   --   Sounds.play("PLY-01")          -- 2D: for everyone (Script) or for this player (LocalScript)
   --   Sounds.play("PLY-01", part)    -- 3D: at a part or attachment
   --   local music = Sounds.play("MUS-01")  ...  Sounds.stop(music)
   local SoundService = game:GetService("SoundService")
   local Debris = game:GetService("Debris")
   local folder = SoundService:WaitForChild("GameSoundLab")

   local Sounds = {}

   function Sounds.play(id: string, at: Instance?): Sound?
   	local template = folder:FindFirstChild(id)
   	if not template then
   		warn("Game Sound Lab: no sound called " .. tostring(id))
   		return nil
   	end
   	local sound = template:Clone()
   	sound.Parent = at or folder
   	sound:Play()
   	if not sound.Looped then
   		sound.Ended:Once(function()
   			sound:Destroy()
   		end)
   		Debris:AddItem(sound, math.max(sound.TimeLength, 55) + 5) -- also cleaned up if it never loads
   	end
   	return sound
   end

   function Sounds.stop(sound: Sound?)
   	if sound then
   		sound:Stop()
   		sound:Destroy()
   	end
   end

   return Sounds
   ```
3. **Make each sound play at its moment** (use `when`, `trigger`, `old_asset`, `status` and what you found
   when scanning):
   - `replace`: change the old sound in place: set the SoundId of the existing Sound objects, or swap the old
     `rbxassetid://` in the script for the new one. It then plays exactly where it did before.
   - `new`: read the `trigger` script, find where the event happens and add `Sounds.play("<ID>", <part>)` for
     effects in the world (3D) or `Sounds.play("<ID>")` for UI sounds (in a LocalScript) and stings. Music and
     ambience loops: start them when their game state begins, keep the returned Sound, `Sounds.stop(...)` it
     when the state ends.
   - Change as little as possible, in the game's own style, and nothing unrelated. Where a sound should play
     is unclear: leave it in the folder only and tell the user.
   - After each sound plays where it should, log `placed <ID> <assetId> <where>` (where = the script paths).
     A sound uploaded again later (the user picked another version) only needs the new SoundId in the folder,
     then a new `placed` line.
4. **Permission for the game** (group games, or a game the Studio user doesn't own): `PATCH
   /asset-permissions-api/v1/assets/permissions`, scopes `["asset-permissions:write"]`, body
   `{"subjectType": "Universe", "subjectId": "<GameId>", "action": "Use", "requests": [{"assetId": "<id>"}]}`
   (several asset ids per call are fine).

### Test and finish
- Press Play (`start_stop_play`) for about 10 seconds, read the console (`get_console_output`) for errors from
  your changes, then Stop. Fix what you broke.
- Don't save or publish the place: the user tests it and publishes (File -> Publish to Roblox).
- Roblox checks new audio first: a new sound can stay silent for a few minutes after it is uploaded.
- Add `done` to the log. Report in a few short lines: how many sounds are on Roblox and in the game, which
  scripts changed, and anything the user still has to do.
