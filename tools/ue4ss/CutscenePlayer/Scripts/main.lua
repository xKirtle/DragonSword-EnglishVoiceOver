-- CutscenePlayer: a development mod (not part of the release) that plays any cutscene on demand, to check its voices
-- without replaying the quest. In the game's console (F10):
--   cs                 list the cutscenes that have a voice track (cutscenes.lua, from tools/cutscenes.py ue4ss)
--   cs <name>          play the one whose name contains <name> (case ignored), e.g.  cs meet_castella
--   cs stop            stop it
--   cs probe           log the game's own cutscene functions and their parameters (for a later version)
-- F7 replays the last one.
--
-- It plays the sequence with the engine's LevelSequencePlayer: the sequence spawns its own characters and camera and
-- plays its voice, music and lip-sync tracks wherever the player is. The scenes were shot at their places in the
-- world, so the backdrop is only right when standing in that area; the sound is right anywhere.

local LIST = require("cutscenes")
local last, player = nil, nil

local function log(s) print("[CutscenePlayer] " .. s .. "\n") end

local function say(ar, s)
    log(s)
    if ar then pcall(function() ar:Log(s) end) end
end

local function load(path)
    local o = StaticFindObject(path)
    if o and o:IsValid() then return o end
    local ok, r = pcall(LoadAsset, path)
    if ok and r and r:IsValid() then return r end
    local ksl = StaticFindObject("/Script/Engine.Default__KismetSystemLibrary")
    ok, r = pcall(function() return ksl:LoadAsset_Blocking(ksl:Conv_SoftObjPathToSoftObjRef(ksl:MakeSoftObjectPath(path))) end)
    if ok and r and r:IsValid() then return r end
    return nil
end

local function world()
    local pc = FindFirstOf("PlayerController")
    if pc and pc:IsValid() then return pc:GetWorld() end
    return nil
end

-- A Lua table for a UE struct with every field set: false, 0 or a nested table by property type, then `over`.
local function struct_table(path, over)
    local t, st = {}, StaticFindObject(path)
    if st and st:IsValid() then
        st:ForEachProperty(function(prop)
            local name, kind = prop:GetFName():ToString(), prop:GetClass():GetFName():ToString()
            if kind == "BoolProperty" then t[name] = false
            elseif kind == "StructProperty" then t[name] = {}
            elseif kind ~= "ObjectProperty" then t[name] = 0 end
        end)
    end
    for k, v in pairs(over) do t[k] = v end
    return t
end

local function stop(ar)
    if player then
        pcall(function() if player:IsValid() then player:Stop() end end)
        player = nil
        say(ar, "stopped")
    end
end

local function play(entry, ar)
    stop(nil)
    local seq = load(entry.path)
    if not seq then return say(ar, "could not load " .. entry.path) end
    local w = world()
    if not w then return say(ar, "no world yet") end
    local settings = struct_table("/Script/MovieScene.MovieSceneSequencePlaybackSettings", {
        bAutoPlay = false, PlayRate = 1.0, StartTime = 0.0, LoopCount = { Value = 0 },
        bRestoreState = true,                     -- remove the sequence's spawned characters when it ends
        bDisableMovementInput = true, bDisableLookAtInput = true, bHidePlayer = true, bHideHud = true,
    })
    local cdo = StaticFindObject("/Script/LevelSequence.Default__LevelSequencePlayer")
    local ok, r = pcall(function() return cdo:CreateLevelSequencePlayer(w, seq, settings, {}) end)
    if not (ok and r and r:IsValid()) then return say(ar, "CreateLevelSequencePlayer failed: " .. tostring(r)) end
    player = r
    ok, r = pcall(function() player:Play() end)
    if not ok then return say(ar, "Play failed: " .. tostring(r)) end
    last = entry
    say(ar, "playing " .. entry.name .. " (voice " .. entry.voice .. ")")
end

local function matches(q)
    q = string.lower(q)
    local hits = {}
    for _, e in ipairs(LIST) do
        local n = string.lower(e.name)
        if n == q then return { e } end
        if string.find(n, q, 1, true) then table.insert(hits, e) end
    end
    return hits
end

-- The game plays its cutscenes through its own code (DCutSceneActor and friends: HUD, the subtitle panel, input).
-- Log what it has, so a later version can call that instead of the engine's player if the subtitles don't show.
local PROBE = { "PlayCutScene_AsyncLevelSequence", "StartCutScene", "FinishCutScene", "TriggerCutScene",
                "ETCutScenePlayInServer", "ETTeamCutScenePlayInServer", "SetCutSceneMode", "OnCutScenePlay",
                "SetCinematicMode", "InitCinemaMode" }
local function probe(ar)
    for _, name in ipairs(PROBE) do
        local fns = FindObjects(0, "Function", name, 0, 0, false) or {}
        if #fns == 0 then say(ar, name .. ": not found") end
        for _, fn in ipairs(fns) do
            if fn:IsValid() then
                local params = {}
                pcall(function()
                    fn:ForEachProperty(function(prop)
                        table.insert(params, prop:GetClass():GetFName():ToString() .. " " .. prop:GetFName():ToString())
                    end)
                end)
                say(ar, fn:GetFullName() .. " (" .. table.concat(params, ", ") .. ")")
            end
        end
    end
end

RegisterConsoleCommandHandler("cs", function(full, params, ar)
    local q = params and params[1]
    if not q then
        for _, e in ipairs(LIST) do say(ar, e.name) end
        say(ar, #LIST .. " cutscenes: cs <part of a name> plays one, cs stop stops it")
    elseif q == "stop" then stop(ar)
    elseif q == "probe" then probe(ar)
    else
        local hits = matches(q)
        if #hits == 1 then play(hits[1], ar)
        elseif #hits == 0 then say(ar, "no cutscene matches " .. q)
        else
            for _, e in ipairs(hits) do say(ar, "  " .. e.name) end
            say(ar, #hits .. " match " .. q .. ": be more specific")
        end
    end
    return true
end)

RegisterKeyBind(Key.F7, function()
    ExecuteInGameThread(function()
        if last then play(last, nil) else log("nothing played yet: use  cs <name>  in the console") end
    end)
end)

log("loaded: " .. #LIST .. " cutscenes; type  cs  in the console (F10)")
