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
hometable()

listdevices(true)