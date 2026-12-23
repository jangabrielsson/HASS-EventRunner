-- EventRunner test app — EventScript rules.
-- Bind names to entities (a bare assignment is a binding; names are strings).
motion = 'binary_sensor.kitchen_motion'
light  = 'light.kitchen'

-- Run once when EventRunner starts.
#startup => log('eventrunner started')

-- %%start evaluates the CONDITION at load (ER7 `.start()`): if the motion
-- sensor is already breached when EventRunner starts, turn the light on.
%%start
motion:breached => light:on

-- Multiline rule: when motion breaches, turn the light on, then off.
motion:breached =>
    light:on;
    wait(15sec);
    light:off

-- Log every light state change.
light:value => log('light changed: %s', light:value)

-- Heartbeat every minute.
@@00:00:30 => log.yellow('eventrunner heartbeat')

-- The button / switch / player rules below need a real device. Bind them, e.g.:
--   button = 'sensor.hue_tap_dial_switch_1'
--   switch = 'switch.living_room'
--   player = 'media_player.vardagsrum_vardagsrum'
-- button:value => log('button pressed: %s', button:value)
-- button:value => motion:value = true
-- switch:isOn => log('switch is on'); wait(3sec); switch:off
-- switch:isOff => log('switch is off')
-- player:volume => log('player volume: %s', player:volume)

#eventrunner_button_pressed{button_id='$b'} => post(#device{id='b1',property='centralSceneEvent',value={keyId=b,keyAttr='Pressed'}})

'b1':central.keyId => log('keyId: %s', 'b1':central.keyId)
'b1':central.keyId == 1 => log('start');post(#fact{n=5,v=1})

-- "Subroutine rules": #fact{...} heads pattern-match like Erlang/Prolog clauses.
-- post(#fact{n=5,v=1}) computes 5! by recursion — each post(#fact{...}) is a call,
-- and the $n>0 constraint is the guard that selects the recursive clause.

#fact{n=0,v='$v'} => log('fact received: %s', v)
#fact{n='$n>0',v='$v'} => post(#fact{n=n-1,v=n*v})

log.red('Rudolph the Red-Nosed Reindeer')

-- 'b1':central.keyId == 2 => player:toggle
-- 'b1':central.keyId == 3 => player:volume = 60
