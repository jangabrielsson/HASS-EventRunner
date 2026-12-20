--syslog('HASS*')

HueButton = 'device_id=f69cfbd3bd3c296cb9fdcd91fbe0de3b'

-- Hue button event handling
#hue_event{id='$id', type='$t', device_id='$did', subtype='$s'} =>
    post(#device{id="device_id="++did, property='centralSceneEvent', value = {keyId=s, keyAttr=t}})

HueButton:central.keyId =>
    log('Hue button %s %s', HueButton:central.keyId, HueButton:central.keyAttr)


