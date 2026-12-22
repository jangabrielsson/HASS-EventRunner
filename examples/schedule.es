-- Schedule examples, run in --offline mode

%%clock:2026-12-20T07:00:00 
%%speed:instant
%%exit:40d

%%%silent
log.yellow("Sunset %s", HHMM(sunset))
log.yellow("Sunrise %s", HHMM(sunrise))
log.yellow("Dusk %s", HHMM(dusk))
log.yellow("Dawn %s", HHMM(dawn))

@sunset & wday("mon") => log("Monday sunset %s", HHMM(sunset)) -- log every Monday

@sunrise & day("last") => log("Last day in month, sunrise %s", HHMM(sunrise)) -- log last day in month

@sunrise & day("lastw") => log("One week before next month, sunrise %s", HHMM(sunrise)) -- log one week before next month

@sunrise & wday("mon") & day("lastw-last") => log("Last Monday in week of month, sunrise %s", HHMM(sunrise)) -- last Monday in week