-- Integration with Hue button events
-- Creates EventScript centralSceneEvent posts. 
-- Allows triggering with button:central.keyId, or button:key
%%silent
#hue_event{id='$id', type='$t', device_id='$did', subtype='$s'} =>
  --log('Hue event %s',event);
  post(#device{id="device_id="++did, property='centralSceneEvent', value = {keyId=s, keyAttribute=t}})

