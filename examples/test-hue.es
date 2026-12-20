--syslog('HASS*')

HueButton = 'device_id=f69cfbd3bd3c296cb9fdcd91fbe0de3b'

#hue_event{id='$id', type='$t', device_id='$did', subtype='$s'} =>
    a = #device{id="device_id="++did, property='centralSceneEvent', value = {keyId=s, keyAttr=t}};
    log('posting device event: %s', a);
    post(a)

'device_id=f69cfbd3bd3c296cb9fdcd91fbe0de3b':central.keyId =>
    log('Hue button 2 pressed')


