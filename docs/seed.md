# Seed files

A **seed file** is a small TOML describing a fake Home Assistant house for
offline work — areas, devices, entities, and their initial states. It lets you
run rules against your *real device names* without a real HASS.

Use it with `--seed FILE` (together with `--offline`):

```sh
eventrunner-cli run eventrunner.toml --offline --seed seed.toml
eventrunner-cli test eventrunner.toml --seed seed.toml --clock "2027-01-02T18:00:00" --assert "light:isOn"
eventrunner-cli discover devices --offline --seed seed.toml
eventrunner-cli serve --offline --seed seed.toml
```

## Format

All sections are optional.

```toml
[[area]]
id = "garden"
name = "Garden"

[[device]]
id = "dev_porch"
name = "Porch light"
area = "garden"                      # an area id

[[entity]]
id = "light.porch"                   # domain.entity
device = "dev_porch"                 # optional device id
state = "off"
device_class = "motion"              # optional; "motion" -> binary_sensor_motion
attributes = { brightness = 120 }    # optional inline table
```

- `area` — `id` + `name`.
- `device` — `id`, optional `name`, optional `area` (an area id).
- `entity` — `id` (`domain.entity`), optional `device` (a device id), `state`,
  optional `device_class`, optional `attributes`.

The seeded house is added **on top of** the built-in demo house. National
letters in names are kept (`Köksö` → `köksö` in the generated hometable).

You still need `[location]` in `eventrunner.toml` for solar triggers, and
`%%clock` / `--clock` to pin schedules.
