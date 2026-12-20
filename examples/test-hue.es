--syslog('HASS*')

HueButton = 'device_id=f69cfbd3bd3c296cb9fdcd91fbe0de3b'
star = "device_id=8dc6cea26ad153de2a479da21704e80c"

-- Hue button event handling
#hue_event{id='$id', type='$t', device_id='$did', subtype='$s'} =>
  --log('Hue event %s',event);
  post(#device{id="device_id="++did, property='centralSceneEvent', value = {keyId=s, keyAttribute=t}})

HueButton:central.keyId =>
  log('Hue button %s %s', HueButton:central.keyId, HueButton:central.keyAttribute)

HueButton:key == '1:initial_press' =>
  star:toggle

HueButton:key == '2:initial_press' =>
  star:value = 90

HueButton:key == '3:initial_press' =>
  star:value = 20

star:value => log('star value %s', star:value)
star:state:trigger => log('star is %s', star:state & 'on' | 'off')

HueButton:key == '4:initial_press' =>
  log("HueButton battery %s%%", HueButton:bat)
  log("Star color %s", star:color);
  log('HH:MM %s', HHMM());
  log('HH:MM:SS %s', HHMMSS());
  log('%s class %s', HueButton, deviceClass(HueButton))
