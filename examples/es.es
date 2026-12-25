-- Eventscript tests and demonstration
%%%silent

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

