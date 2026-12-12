-- VOProbe round 8: read the dialogue line on screen, so a mod can play English voice for lines that have no voice row.
-- What the earlier rounds found (12 Dec 2026):
--  * the dialogue panel is a DPanelDialog_C widget (class DPanelNPCDialog); a new one is made per conversation
--  * the line is drawn one character per entry widget (DUWG_TextListItem_C, field TextBox) in the panel's
--    FirstLineList / SecondLineList / ThirdLineList ListViews; entries are pooled, so their order is not the line's
--  * the list items carry no text, and ListView.GetEntryWidgetFromItem gave nothing back
--  * GameplayStatics.SpawnSound2D plays one of our clips fine (F8)
-- Round 8 maps each entry widget to its item with UserObjectListEntryLibrary.GetListItemObject, and the item's place
-- in its list gives the character's place in the line. Logged as "[VOProbe] <time> line <speaker> | <row> / <row>".

local TEST_CLIP = "/Game/Sound/Voice/Quest_Voice/C1_MQ001/Dialog_voc_1000101_050_Lute.Dialog_voc_1000101_050_Lute"
local LISTS = { "FirstLineList", "SecondLineList", "ThirdLineList" }
local last, playing, warned = nil, nil, {}

local function warn(key, err)
    if not warned[key] then warned[key] = true; print("[VOProbe] " .. key .. ": " .. tostring(err) .. "\n") end
end

local function visible_panel()
    for _, p in ipairs(FindAllOf("DPanelDialog_C") or {}) do
        local ok, shown = pcall(function()
            return p:IsValid() and not string.find(p:GetFullName(), "Default__", 1, true) and p:IsVisible() and p:IsInViewport()
        end)
        if ok and shown then return p end
    end
    return nil
end

local function read_line(p)
    -- item full name -> {list number, position}
    local where, counts = {}, {}
    for li, lv in ipairs(LISTS) do
        local ok, err = pcall(function()
            local items = p[lv]:GetListItems()
            counts[li] = #items
            for k = 1, math.min(#items, 400) do
                local it = items[k]:get()
                if it and it:IsValid() then where[it:GetFullName()] = { li, k } end
            end
        end)
        if not ok then warn("items " .. lv, err); counts[li] = 0 end
    end
    local rows = {}
    for li = 1, #LISTS do
        rows[li] = {}
        for k = 1, counts[li] or 0 do rows[li][k] = "_" end
    end
    local lib = StaticFindObject("/Script/UMG.Default__UserObjectListEntryLibrary")
    local pname = p:GetFullName()
    pname = string.match(pname, "(DPanelDialog_C_%d+)") or pname
    for _, w in ipairs(FindAllOf("DUWG_TextListItem_C") or {}) do
        pcall(function()
            if not w:IsValid() then return end
            if not string.find(w:GetFullName(), pname, 1, true) then return end
            local it = lib:GetListItemObject(w)
            if not (it and it:IsValid()) then return end
            local pos = where[it:GetFullName()]
            if not pos then return end
            local tb = w.TextBox
            if tb and tb:IsValid() then rows[pos[1]][pos[2]] = tb:GetText():ToString() end
        end)
    end
    local out = {}
    for li = 1, #LISTS do
        if #rows[li] > 0 then table.insert(out, table.concat(rows[li], "")) end
    end
    return table.concat(out, " / ")
end

local function poll()
    local p = visible_panel()
    if not p then
        if last and last ~= "(closed)" then last = "(closed)"; print("[VOProbe] dialogue closed\n") end
        return
    end
    local who, body = "?", "?"
    pcall(function() who = p.NpcName:GetText():ToString() end)
    local ok, err = pcall(function() body = read_line(p) end)
    if not ok then warn("read_line", err) end
    local cur = who .. " | " .. body
    if cur ~= last then
        last = cur
        print(string.format("[VOProbe] %.2f line %s\n", os.clock(), cur))
    end
end

LoopAsync(150, function()
    ExecuteInGameThread(function()
        local ok, err = pcall(poll)
        if not ok then warn("poll", err) end
    end)
    return false
end)

RegisterKeyBind(Key.F8, function()
    ExecuteInGameThread(function()
        if playing and playing:IsValid() then
            pcall(function() playing:Stop() end); playing = nil
            print("[VOProbe] F8: stopped\n"); return
        end
        local ok, err = pcall(function()
            local snd = StaticFindObject(TEST_CLIP)
            if not (snd and snd:IsValid()) then snd = LoadAsset(TEST_CLIP) end
            local gs = StaticFindObject("/Script/Engine.Default__GameplayStatics")
            playing = gs:SpawnSound2D(FindFirstOf("PlayerController"), snd, 1.0, 1.0, 0.0, nil, false, true)
            print("[VOProbe] F8: playing " .. snd:GetFullName() .. "\n")
        end)
        if not ok then print("[VOProbe] F8 failed: " .. tostring(err) .. "\n") end
    end)
end)

print("[VOProbe] round 8 loaded: dialogue lines are logged as they change; F8 plays a test clip\n")
