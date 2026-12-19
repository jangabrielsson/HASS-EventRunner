-- Hasser test app — EventScript rules.
-- Bindings (motion / light / button) come from hasser.toml [bindings].

-- #startup => syslog('HASS')

-- Run once when Hasser starts.
#startup => log('hasser started')

-- %%start evaluates the CONDITION at load (ER7 `.start()`): if the motion
-- sensor is already breached when Hasser starts, turn the light on.
%%start
motion:breached => light:on

-- Multiline rule: when motion breaches, turn the light on, then off.
motion:breached =>
    light:on;
    wait(15sec);
    light:off

-- Log every light state change.
light:value => log('light changed: %s', light:value)

-- Log when the button is pressed, and breach the motion for testing.
button:value => log('button pressed: %s', button:value)
button:value => motion:value = true

-- Heartbeat every minute.
@@00:00:05 => log('hasser heartbeat')

#hasser_button_pressed{button_id='$b'} => log('button %s pressed', b)
