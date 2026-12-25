-- Eventscript tests and demonstration
%%%silent

a = 33
function foo()
  local a = 42;
  log('The value of a is %d', a);
  for i=1,1 do
    log('Inside the do block');
    local a = 100;
    log('The value of a inside the for block is %d', a);
  end;
  log('Back outside the for block, the value of a is %d', a);
end

foo()

log('The value of a outside the function is %d', a);