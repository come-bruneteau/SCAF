-- INSTALL: Saved Games/DCS/Scripts/Export.lua (merge callbacks with other tools).
-- Ports localhost: 50500 (Core), 50503 (OpenXR bridge high-rate attitude).
local HOST = "127.0.0.1"
local PORT = 50500
local ATTITUDE_PORT = 50503
local TELEMETRY_INTERVAL = 0.2
local ATTITUDE_INTERVAL = 1 / 60

local udp = nil
local attitude_udp = nil
local last_send = -1
local last_attitude_send = -1
local sequence = 0
local mission_started = false

local function json_number(value)
    if type(value) ~= "number" or value ~= value or value == math.huge or value == -math.huge then
        return "null"
    end
    return string.format("%.6f", value)
end

local function json_string(value)
    value = tostring(value or "unknown")
    return '"' .. value:gsub('[%z\1-\31\\"]', function(c)
        local escapes = {['\\']='\\\\', ['"']='\\"', ['\n']='\\n', ['\r']='\\r', ['\t']='\\t'}
        return escapes[c] or string.format('\\u%04x', string.byte(c))
    end) .. '"'
end

local function safe_number(value)
    if type(value) ~= "number" or value ~= value or value == math.huge or value == -math.huge then
        return "null"
    end
    return string.format("%.8f", value)
end

local function open_udp(socket, port)
    local client, err = socket.udp()
    if not client then return nil, err end
    client:settimeout(0)
    local ok, connect_err = client:setpeername(HOST, port)
    if not ok then client:close(); return nil, connect_err end
    return client
end

function LuaExportStart()
    package.path = package.path .. ";.\\LuaSocket\\?.lua"
    package.cpath = package.cpath .. ";.\\LuaSocket\\?.dll"
    local ok, socket = pcall(require, "socket")
    if not ok then
        log.write("SCAF", log.ERROR, "LuaSocket unavailable: " .. tostring(socket))
        return
    end
    udp = open_udp(socket, PORT)
    attitude_udp = open_udp(socket, ATTITUDE_PORT)
    if not udp then log.write("SCAF", log.ERROR, "Could not open UDP 50500") end
    if not attitude_udp then log.write("SCAF", log.WARNING, "Could not open UDP 50503") end
    sequence = 0
    mission_started = false
    last_send = -1
    last_attitude_send = -1
end

local function read_telemetry(time, self_data)
    local engine = LoGetEngineInfo()
    local acceleration = LoGetAccelerationUnits()
    local location = self_data.LatLongAlt or {}
    sequence = sequence + 1
    return string.format(
        '{"protocol":"scaf.telemetry","version":1,"type":"aircraft.state",' ..
        '"sequence":%d,"timestamp":%s,"aircraft":{"type":%s},"data":{' ..
        '"speed_mps":%s,"altitude_m":%s,"fuel_internal_kg":%s,"fuel_external_kg":%s,' ..
        '"acceleration_g":{"x":%s,"y":%s,"z":%s},' ..
        '"position":{"lat_deg":%s,"lon_deg":%s,"alt_m":%s},' ..
        '"attitude":{"pitch_rad":%s,"bank_rad":%s},' ..
        '"local_position":{"x_m":%s,"y_m":%s}}}',
        sequence, json_number(time), json_string(self_data.Name),
        json_number(LoGetIndicatedAirSpeed()), json_number(LoGetAltitudeAboveSeaLevel()),
        json_number(engine and engine.fuel_internal), json_number(engine and engine.fuel_external),
        json_number(acceleration and acceleration.x), json_number(acceleration and acceleration.y),
        json_number(acceleration and acceleration.z),
        json_number(location.Lat), json_number(location.Long), json_number(location.Alt),
        json_number(self_data.Pitch), json_number(self_data.Bank),
        json_number(self_data.Position and self_data.Position.x),
        json_number(self_data.Position and self_data.Position.z))
end

function LuaExportAfterNextFrame()
    if not udp and not attitude_udp then return end
    local time = LoGetModelTime()
    if not time then return end
    if (last_send >= 0 and time < last_send) or (last_attitude_send >= 0 and time < last_attitude_send) then
        last_send = -1
        last_attitude_send = -1
        sequence = 0
        if mission_started and udp then
            udp:send('{"protocol":"scaf.session","version":1,"type":"session.end"}')
        end
        mission_started = false
    end
    local need_slow = udp and (last_send < 0 or time - last_send >= TELEMETRY_INTERVAL)
    local need_fast = attitude_udp and (last_attitude_send < 0 or time - last_attitude_send >= ATTITUDE_INTERVAL)
    if not need_slow and not need_fast then return end
    local self_data = LoGetSelfData()
    if not self_data then return end
    if udp and not mission_started then
        -- Start only after a controllable aircraft exists (not while in DCS menus).
        udp:send('{"protocol":"scaf.session","version":1,"type":"session.start"}')
        mission_started = true
    end

    if need_fast then
        -- LoGetSelfData Pitch/Bank angles in radians. The Mach export may be absent on some aircraft.
        local mach = nil
        if type(LoGetMachNumber) == "function" then
            local ok, value = pcall(LoGetMachNumber)
            if ok then mach = value end
        end
        local payload = "SA2," .. safe_number(time) .. "," .. safe_number(self_data.Pitch) .. "," ..
                        safe_number(self_data.Bank) .. "," .. safe_number(mach)
        attitude_udp:send(payload)
        last_attitude_send = time
    end

    if need_slow then
        local ok, message = pcall(read_telemetry, time, self_data)
        if ok and message then
            udp:send(message)
        elseif not ok then
            log.write("SCAF", log.ERROR, tostring(message))
        end
        last_send = time
    end
end

function LuaExportStop()
    if udp and mission_started then
        -- Best-effort UDP event; receiver also closes after idle timeout / Ctrl+C.
        udp:send('{"protocol":"scaf.session","version":1,"type":"session.end"}')
    end
    mission_started = false
    if udp then udp:close(); udp = nil end
    if attitude_udp then attitude_udp:close(); attitude_udp = nil end
end
