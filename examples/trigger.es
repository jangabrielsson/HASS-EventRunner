-- Trigger examples, run in --offline mode
%%clock:2026-12-20T07:00:00 
--%%speed:instant
--%%exit:40d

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

%%start
HT.kitchen.light:trigger => log.white('Kitchen light is %s', HT.kitchen.light:isOn & 'on' | 'off')
HT.kitchen.light:isOn => wait(5); HT.kitchen.light:off
@07:00:05 => log.white('Turning light on'); HT.kitchen.light:on