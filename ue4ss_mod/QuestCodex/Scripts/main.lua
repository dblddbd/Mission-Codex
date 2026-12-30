-- ============================================================================
-- Wandering Sword - QuestCodex (UE4SS Live Bridge)
-- Reads real-time quest states directly from UQuestManager in game memory,
-- tracks current map, and pushes live updates to QuestCodexOverlay.exe (F6).
-- ============================================================================

local MOD_NAME = "[QuestCodex]"

-- Resolve mod base directory from this script's path
local function get_mod_dir()
    local src = debug.getinfo(1, "S").source or ""
    if src:sub(1, 1) == "@" then src = src:sub(2) end
    src = src:gsub("/", "\\")
    local dir = src:match("^(.*\\)Scripts\\[^\\]+$")
    return dir or ".\\"
end

local MOD_DIR = get_mod_dir()
local OVERLAY_DIR = MOD_DIR .. "overlay\\"
local OVERLAY_EXE = OVERLAY_DIR .. "QuestCodexOverlay.exe"
local STATE_FILE  = OVERLAY_DIR .. "live_state.json"
local STATE_TMP   = OVERLAY_DIR .. "live_state.tmp"
local IDS_FILE    = OVERLAY_DIR .. "quest_ids.lua"

local WATCH_IDS = {}
do
    local ok, tbl = pcall(dofile, IDS_FILE)
    if ok and type(tbl) == "table" then
        WATCH_IDS = tbl
        print(string.format("%s Loaded %d watch quest IDs.\n", MOD_NAME, #WATCH_IDS))
    else
        print(string.format("%s Warning: could not load %s\n", MOD_NAME, IDS_FILE))
    end
end

local last_state_sig = ""
local last_write_ts = 0
local sync_pending = false
local hooks_registered = false

local function json_escape(s)
    if not s then return "" end
    return tostring(s):gsub("\\", "\\\\"):gsub('"', '\\"'):gsub("\n", "\\n"):gsub("\r", "")
end

local function write_state_atomic(state_sig, payload)
    local now = os.time()
    -- Write immediately on state/map change; otherwise only send a lightweight heartbeat every 5 seconds
    if state_sig == last_state_sig and (now - last_write_ts) < 5 then
        return
    end
    local f = io.open(STATE_TMP, "wb")
    if f then
        f:write(payload)
        f:close()
        os.remove(STATE_FILE)
        local ok = os.rename(STATE_TMP, STATE_FILE)
        if not ok then
            local f2 = io.open(STATE_FILE, "wb")
            if f2 then
                f2:write(payload)
                f2:close()
            end
        end
    else
        local f2 = io.open(STATE_FILE, "wb")
        if f2 then
            f2:write(payload)
            f2:close()
        end
    end
    last_state_sig = state_sig
    last_write_ts = now
end

local function find_quest_manager()
    local ok, qm = pcall(FindFirstOf, "QuestManager")
    if ok and qm and qm:IsValid() then
        return qm
    end
    local ok2, gi = pcall(FindFirstOf, "JHGameInstance")
    if ok2 and gi and gi:IsValid() then
        local ok3, qm2 = pcall(function() return gi:GetQuestManager() end)
        if ok3 and qm2 and qm2:IsValid() then
            return qm2
        end
    end
    return nil
end

local function get_current_map_name()
    local ok, pc = pcall(FindFirstOf, "PlayerController")
    if ok and pc and pc:IsValid() then
        local ok2, world = pcall(function() return pc:GetWorld() end)
        if ok2 and world and world:IsValid() then
            local ok3, fname = pcall(function() return world:GetFName():ToString() end)
            if ok3 and type(fname) == "string" and #fname > 0 then
                return fname
            end
        end
    end
    return ""
end

local function read_live_quests(qm)
    local states = {}
    local count = 0

    -- Strategy 1: Direct TMap QuestInfoMap iteration (captures 100% of touched quests!)
    local map_ok = pcall(function()
        local qmap = qm.QuestInfoMap
        if qmap and qmap.ForEach then
            qmap:ForEach(function(KeyElem, ValElem)
                local qid = KeyElem:get()
                if type(qid) == "number" and qid > 0 then
                    local st = 0
                    local ok_st, res = pcall(function() return qm:GetQuestStep(qid) end)
                    if ok_st and type(res) == "number" then
                        st = res
                    else
                        local qinfo = ValElem:get()
                        if qinfo and qinfo:IsValid() then
                            local ok_sp, sp = pcall(function() return qinfo.Spec.Step end)
                            if ok_sp and type(sp) == "number" then st = sp end
                        end
                    end
                    if st and st > 0 then
                        states[qid] = st
                        count = count + 1
                    end
                end
            end)
        end
    end)

    -- Strategy 2: If QuestInfoMap returned 0 items (e.g. TMap layout diff), query GetQuestStep over WATCH_IDS
    if (not map_ok) or count == 0 then
        pcall(function()
            if qm.GetQuestStep then
                for i = 1, #WATCH_IDS do
                    local qid = WATCH_IDS[i]
                    local ok_s, st = pcall(function() return qm:GetQuestStep(qid) end)
                    if ok_s and type(st) == "number" and st > 0 then
                        states[qid] = st
                        count = count + 1
                    end
                end
            end
        end)
    end

    return states, count
end

local function sync_now()
    sync_pending = false
    local qm = find_quest_manager()
    local map_name = get_current_map_name()

    if not qm then
        local sig = "0|" .. map_name
        local payload = string.format(
            '{"source":"ue4ss","in_game":false,"map":"%s","ts":%d,"states":{}}',
            json_escape(map_name), os.time()
        )
        write_state_atomic(sig, payload)
        return
    end

    local states, count = read_live_quests(qm)
    local parts = {}
    for qid, st in pairs(states) do
        parts[#parts + 1] = string.format('"%d":%d', qid, st)
    end
    table.sort(parts)
    local states_str = table.concat(parts, ",")
    local sig = "1|" .. map_name .. "|" .. states_str

    local payload = string.format(
        '{"source":"ue4ss","in_game":true,"map":"%s","count":%d,"ts":%d,"states":{%s}}',
        json_escape(map_name), count, os.time(), states_str
    )
    write_state_atomic(sig, payload)
end

local function schedule_sync()
    if sync_pending then return end
    sync_pending = true
    ExecuteWithDelay(150, function()
        ExecuteInGameThread(function()
            pcall(sync_now)
        end)
    end)
end

local function try_register_hooks()
    if hooks_registered then return end
    local targets = {
        "/Script/JH.QuestManager:JumpStep",
        "/Script/JH.QuestManager:FailQuest",
        "/Script/JH.QuestManager:ClearAllQuest",
        "/Script/JH.QuestManager:ClearChildQuest",
        "/Script/Engine.PlayerController:ClientRestart",
    }
    local hooked = 0
    for _, path in ipairs(targets) do
        local ok = pcall(function()
            RegisterHook(path, function()
                schedule_sync()
            end)
        end)
        if ok then hooked = hooked + 1 end
    end
    if hooked > 0 then
        hooks_registered = true
        print(string.format("%s Registered %d live quest hooks.\n", MOD_NAME, hooked))
    end
end

-- Auto-launch companion in-game floating panel silently
local function launch_overlay()
    local f = io.open(OVERLAY_EXE, "rb")
    if f then
        f:close()
        print(string.format("%s Launching overlay: %s\n", MOD_NAME, OVERLAY_EXE))
        -- Use /D so spaces in game install path (e.g. "Wandering Sword") never break cmd start quoting
        local cmd = string.format('start "" /D "%s" "QuestCodexOverlay.exe" --ue4ss-mode', OVERLAY_DIR)
        os.execute(cmd)
    else
        print(string.format("%s Overlay exe not found at: %s\n", MOD_NAME, OVERLAY_EXE))
    end
end

-- Startup sequence
launch_overlay()

-- Register F7 as manual force-refresh inside game (F6 is handled globally by overlay for instant toggle)
pcall(function()
    RegisterKeyBind(Key.F7, function()
        print(MOD_NAME .. " Manual sync triggered (F7).\n")
        last_state_sig = ""
        last_write_ts = 0
        schedule_sync()
    end)
end)

-- Periodic heartbeat + delayed hook registration (waits until game subsystems load)
LoopAsync(1500, function()
    ExecuteInGameThread(function()
        if not hooks_registered then
            pcall(try_register_hooks)
        end
        pcall(sync_now)
    end)
    return false -- keep running
end)

print(MOD_NAME .. " UE4SS Live Bridge initialized. Press F6 in-game to open Quest Codex.\n")
