-- list all devices
-- listdevices()

-- list all devices with their entities
-- listdevices(true)
%%%silent

log.yellow("🚀 HASS EventRunner v%s", ER.version)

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

for _,d in ipairs(ER.devices()) do
  log.white('%s %s %s', d.name, d.id, ER.type(d.id));
  log.white('  facets=%s props=%s actions=%s', d.facets, d.props, d.actions);
  for _,e in ipairs(d.entities) do
    local ei = ER.entityInfo(e)
    log.white('  Entity: %s %s', ei.id, ei.type);
  end
end 

