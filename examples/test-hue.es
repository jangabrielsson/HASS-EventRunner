--syslog('HASS*')

HueButton = 'device_id=f69cfbd3bd3c296cb9fdcd91fbe0de3b'
star = "device_id=8dc6cea26ad153de2a479da21704e80c"

-- Hue button event handling
#hue_event{id='$id', type='$t', device_id='$did', subtype='$s'} =>
    post(#device{id="device_id="++did, property='centralSceneEvent', value = {keyId=s, keyAttr=t}})

HueButton:central.keyId =>
    log('Hue button %s %s', HueButton:central.keyId, HueButton:central.keyAttr)

HueButton:central.keyId == 1 & HueButton:central.keyAttr == 'initial_press' =>
  log('turn on star');
  star:on

HueButton:central.keyId == 2 & HueButton:central.keyAttr == 'initial_press' =>
  log('turn off star');
  star:off