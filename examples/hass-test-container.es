log.yellow("🚀 HASS EventRunner v%s", ER.version)

balkong = {
  balkong = 'device_id=4e8c79d97e01a7e434ee8c0225ab2c17',  -- light
  balkongen = 'device_id=3308771f316ea0a26568028a2c1f8fd5',  -- light
 }
bedroom = {
  bedroom = 'device_id=fa0e83fe461853bb80d5ab3624209cb4',  -- light
  roofLamp = 'device_id=708fa5196f7845cc2cabc68c9b8e3447',  -- light
 }
bedroomStar = {
  bedroomStar = 'device_id=d424141a67a4ed14b2d7baa21b91fbdc',  -- light
  guestWindow = 'device_id=f75654458824bbb255d62012e367d681',  -- light
  hueTapDialSwitch1 = 'device_id=676cc3d151d4d06f4f065bc27568d6ef',  -- sensor
 }
guestStar = {
  bedroomWindows = 'device_id=e14d9b0ebdb961c14e16078fdb42739e',  -- light
  guestStar = 'device_id=8dc6cea26ad153de2a479da21704e80c',  -- light
 }
hall = {
  hall = 'device_id=8f730c0f33dd10d714b4425fb657236a',  -- light
  newBridge = 'device_id=a16423623d6867662b66cf7199a6b55f',  -- sensor
  roof1 = 'device_id=0140d21c4e79b780960981b6cbbc441b',  -- light
  roof2 = 'device_id=248329a9fbe50ee269102ee0a894a2bd',  -- light
  roof3 = 'device_id=e62e0c4cf4724418f4c1bd49843e185a',  -- light
  roof4 = 'device_id=dd5d9e52cd5cb3b9f6cde872829f42be',  -- light
  roof5 = 'device_id=d4ffd2354a6f35201fb0ca864afa6555',  -- light
 }
kontor = {
  kontor = 'device_id=ecfbd94c69b4123a3c70c5fb8cc79403',  -- media_player
 }
kKs = {
  kKs = 'device_id=18b9e0e11107aabc935328dbd25c7e21',  -- light
  kKs1 = 'device_id=59a73683a139f08c661442967c36d3cd',  -- light
  kKs2 = 'device_id=9507b2fcb1485d29f3e38a11a05011be',  -- light
 }
livingRoom = {
  hueColorLamp1 = 'device_id=15d1ebf3061275efbbd7380004fcf7a6',  -- light
  hueDimmerSwitch2 = 'device_id=f69cfbd3bd3c296cb9fdcd91fbe0de3b',  -- sensor
  leftWindow = 'device_id=1b8c336dafb6536fc0482a959004f8bf',  -- light
  livingRoom = 'device_id=258e6cd97cf90b8c5bd47786b81c53ff',  -- light
  middleWindow = 'device_id=44b7f8d8677f9269addc0454d193b5bf',  -- light
  rightWindow = 'device_id=3e783075ff3076f87bc75354678063c7',  -- light
  starLeft = 'device_id=826cbae7b5276b014cf68c9ede665801',  -- light
  starMiddle = 'device_id=8ead1c9bae870e840b0f9fe28b1d5b68',  -- light
  starRight = 'device_id=a7ff3f2c91551adcb2ffb07b8392e6d1',  -- light
  table1 = 'device_id=a0e26bc73ab81d97938da6d8b1de8af7',  -- light
  table2 = 'device_id=c068500fce13cb270116b094822b9c9c',  -- light
 }
noRoom = {
  backup = 'device_id=a08ffca0fcfeebc697124fc97af461d4',  -- sensor_enum
  dimmerSwitch = 'device_id=988b68139b9706b46b1b280d249368e1',  -- sensor
  frontDoor = 'device_id=e510492aa10446d4d1efa938fa151824',  -- sensor
  googleTranslateEnCom = 'device_id=23689e86d185464de0b1ff1216c135b6',  -- tts
  gymet = 'device_id=2a3488b594ac6666a44a288b269dece6',  -- light
  home = 'device_id=f1638231d5d02c76578dfe80256cab93',  -- weather
  hueColorSpot1 = 'device_id=bd79d519e4e1de115b2fd2dcaa00c5b1',  -- light
  kitchenIsland = 'device_id=32f66842ab2aca50dbef5c5c73c4a2e2',  -- light
  kitchenTable = 'device_id=ebca33985738c43b8dcfe2dcc49f78ee',  -- light
  livingRoomSensor = 'device_id=6b3675221f13190320411c75a601c58d',  -- sensor
  livingRoomWallSwitch = 'device_id=dfe9e90886096655521190b1f0b92fe3',  -- sensor
  media = 'device_id=4b2a9829e52e7382bb14471148d22b24',  -- switch
  mushroom = 'device_id=41c2ef8532160651ddeec601593c0fd1',  -- switch
  myalarmpanel = 'device_id=910dd5a0404dee02deae9d999a184165',  -- alarm_control_panel
  mybutton = 'device_id=3910699c7a72f4c8e1bb1ee08fbdfab1',  -- button
  mylight = 'device_id=843bdc56761d5b1bd5a7bf2677bd7981',  -- light
  mylight2 = 'device_id=ae57590b2b7a241b48467aa47683d1f0',  -- light
  mylock = 'device_id=8da5a16ece183c0752512e40a0c14ad4',  -- lock
  myplayer = 'device_id=52efaf7524aee30fa05f0c57b7360807',  -- media_player
  mysensor = 'device_id=877f5b5394308b736201cd32b34bacf9',  -- binary_sensor
  myshades = 'device_id=f27802d45d425997725e6b92d21f74df',  -- cover
  myswitch = 'device_id=7f6dbe7638c1b82484bcddf2ecef7ed9',  -- switch
  mythermostat = 'device_id=37e51dbde82a34fa7645679fa578c686',  -- climate
  notifyEntity = 'device_id=ff0735a067f073ff6e206fdd164f2ee1',  -- switch
  persistent = 'device_id=859f9b49af4c8ba2353d1e4482040a09',  -- switch
  secureBatteryCamera1 = 'device_id=a4b90e1c07f1535f2915866ab0a2b6c1',  -- sensor
  stars = 'device_id=b03ea806cf65df75a707be479526cc40',  -- light
  sun = 'device_id=568d3851995816e01320d7948f837f23',  -- sensor_timestamp
  supernotify = 'device_id=1a1c03687d92e42730f8bf516bc4ea58',  -- switch
  supernotify_2 = 'device_id=74a1741120b7cea61254680311f79ee0',  -- sensor
  tts = 'device_id=f6bc36fd05e9d43288de7d46e6cafd85',  -- switch
  virtualComponents = 'device_id=dcfcd8208f3a72b222f05b65d843fb9e',  -- switch
  windowLights = 'device_id=7baaafccd67dfb3492b1ff136266920d',  -- light
  buttonCard = 'device_id=57e12c962754248efbd19ef6efca3aba',  -- switch
 }
rest = {
  hueSmartPlug1 = 'device_id=1e32e5e3718fa2039c5e1847ac9fb6aa',  -- light
  hueWhiteLamp1 = 'device_id=1d7ce93337b410d5718ccf03b6bfa817',  -- light
  rest = 'device_id=7f7bbea15f5ba34b7ad6198df4183b84',  -- light
 }
vardagsrum = {
  vardagsrum = 'device_id=2fa3c46577c861e465e4ab4b68984945',  -- media_player
 }

player = 'device_id=2fa3c46577c861e465e4ab4b68984945'
--@now+1 => log('play'); player:stop


#speak{msg='$m'} =>
  service('tts.speak', {
    entity_id = 'tts.google_translate_en_com',
    cache = true,
    media_player_entity_id = 'media_player.vardagsrum_vardagsrum',
    message = m
  })

--post(#speak{msg='Hello world"'})

function persistentMessage(title,msg,id)
  service('persistent_notification.create', {
    title = title,
    message = msg,
    notification_id = id
  })
end

function persistentMessageDismiss(id)
  service('persistent_notification.dismiss', {
    notification_id = id
  })
end

@now+5s => 
  log('Message set');
  persistentMessage('Water Leak Detected', 'Moisture detected by the **kitchen sink** sensor.', 'kitchen_leak');
  wait(10s);
  log('Message dismissed');
  persistentMessageDismiss('kitchen_leak')

a = noRoom.notifyEntity
