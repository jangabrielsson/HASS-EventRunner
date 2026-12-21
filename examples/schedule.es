%%clock:2027-12-20T07:00:00 
%%speed:instant
%%exit:30d

log("sunset %s", HHMM(sunset))
@sunset & wday("mon") => log("Hello, world!")

