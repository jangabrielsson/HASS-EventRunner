-- Trigger examples, run in --offline mode
%%clock:2026-12-20T07:00:00 
--%%speed:instant
--%%exit:40d
%%%syscolor:blue

log.yellow("🚀 HASS EventRunner v%s", ER.version)

%%silent
HT = {
  kitchen = {
    light = 'device_id=dev_kitchen_light',  -- light
    motion = 'device_id=dev_kitchen_motion',  -- binary_sensor_motion
  },
  livingRoom = {
    light = 'device_id=dev_living_light',  -- light
    motion = 'device_id=dev_living_motion',  -- binary_sensor_motion
    thermostat = 'device_id=dev_thermostat',  -- climate
  }
 }

for k,v in pairs(HT) do defvar(k,v) end

-- kitchen.light:on
-- log('Light on, status: %s', kitchen.light:isOn & 'on' | 'off')

-- %%start
-- kitchen.light:trigger => log.white('Kitchen light is %s', kitchen.light:isOn & 'on' | 'off')
-- kitchen.light:isOn => wait(5); kitchen.light:off
-- @07:00:05 => log.white('Turning light on'); kitchen.light:on

-- triggerVar pump

-- trueFor(5s, pump) => log.white('Pump has been on for %d seconds', 5*again(4))

-- @now+1s => log('Pump on'); pump = true
-- @now+18s => log('Pump off'); pump = false

-- @sunset =>
--  log('Sunset triggered');
--  log('Sunset handling complete')

@07:00:05 => log('Custom time triggered')