-- Schedule examples, run in --offline mode

%%clock:2026-12-20T07:00:00 
%%speed:instant
%%exit:31d

log.yellow("🚀 HASS EventRunner v%s", ER.version)

%%%silent
log.yellow("Sunset %s", HHMM(sunset))
log.yellow("Sunrise %s", HHMM(sunrise))
log.yellow("Dusk %s", HHMM(dusk))
log.yellow("Dawn %s", HHMM(dawn))

@sunset & wday("mon") => log("Monday sunset %s", HHMM(sunset)) -- log every Monday

@sunrise & day("last") => log("Last day in month, sunrise %s", HHMM(sunrise)) -- log last day in month

@sunrise & day("lastw") => log("One week before next month, sunrise %s", HHMM(sunrise)) -- log one week before next month

@sunrise & wday("mon") & day("lastw-last") => log("Last Monday in week of month, sunrise %s", HHMM(sunrise)) -- last Monday in week

@now+5 & day("20")=> log("Now plus 5 seconds!") -- log 5 seconds from now

@{15:00,17:00} & wday("sun") => log("Sunday at 15:00 or 17:00") -- log on Sundays at 15:00 or 17:00