-- Eventscript tests and demonstration
%%%silent

log.yellow("🚀 HASS EventRunner v%s", ER.version)

function bar()
  case timeparts().wday
  || 1 >> log('Today is Sunday');
    || 2 >> log('Today is Monday');
    || 3 >> log('Today is Tuesday');
    || 4 >> log('Today is Wednesday');
    || 5 >> log('Today is Thursday');
    || 6 >> log('Today is Friday');
    || 7 >> log('Today is Saturday')
  end
end
bar()

a = 33
log('The value of a before calling foo is %d', a);
function foo()
  local a = 42;
  log('The value of a inside foo is %d', a);
  do
    local a = 100;
    log('The value of a inside the do block is %d', a);
  end
  log('Back outside the do block, the value of a is %d', a);
end

foo()

log('The value of a outside the function is %d', a);

log(strftime("(%Y-%m-%d, %A)"))

