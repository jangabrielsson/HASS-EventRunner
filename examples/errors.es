-- Test file for EventScript error handling
-- Rules here may not work, or work if we fixed it, or throw errors om purpose
-- Intentionally contains mistakes for testing error handling

-- @sunset &k day('mon') => log('Monday!')

@{sunrise,sunset} & wday(sun) => log("ok") 