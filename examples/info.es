-- list all devices
-- listdevices()

-- list all devices with their entities
-- listdevices(true)
%%%silent

hass = hassInfo()
log.yellow('HASS version: %s', hass.version)
log.yellow('HASS name: %s', hass.name)
log.yellow('HASS timezone: %s', hass.timezone)
log.yellow('HASS latitude: %s', hass.latitude)
log.yellow('HASS longitude: %s', hass.longitude)
log.yellow('HASS elevation: %s', hass.elevation)
log.yellow('HASS currency: %s', hass.currency)

-- show a home table with the installed devices ( <room>.<device>)
-- hometable()

for _,d in ipairs(getDevices()) do
  log('%s',d);
  log.white('%s %s %s', d.name, d.id, deviceClass(d.id)); 
  for _,e in ipairs(d.entities) do
    local ei = entityInfo(e)
    --log("E %s", ei)
    log.white('  Entity: %s %s %s %s', ei.id, ei.type, ei.attributes, ei.actions);
  end
end 

log('DeviceClass %s', deviceClass('vardagsrum'))

vd = "device_id=2fa3c46577c861e465e4ab4b68984945"
'vardagsrum':play
--vd:stop