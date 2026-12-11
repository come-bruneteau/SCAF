-- SCAF Mission Validator: append mission launch events for offline analysis.
-- Install in Saved Games/DCS/Scripts/Hooks/. No admin access required.
-- Does not execute .miz content or interfere with mission triggers.
local callbacks = {}

local function record_launch()
    if not DCS or type(DCS.getMissionFilename) ~= 'function' then return end
    if not lfs or type(lfs.writedir) ~= 'function' then return end
    local ok, filename = pcall(DCS.getMissionFilename)
    if not ok or type(filename) ~= 'string' or not filename:lower():match('%.miz$') then return end
    if filename:find('[\r\n\t]') then return end
    local root = lfs.writedir()
    if type(root) ~= 'string' then return end
    local file = io.open(root .. 'Scripts/SCAF_mission_events.tsv', 'ab')
    if not file then return end
    file:write(tostring(os.time()), '\t', filename, '\n')
    file:close()
end

function callbacks.onSimulationStart() record_launch() end
if DCS and type(DCS.setUserCallbacks) == 'function' then
    DCS.setUserCallbacks(callbacks)
end
