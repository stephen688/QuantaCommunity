-- KEYS: detail, lease. ARGV: owner, operation, observed detail, new detail, TTL seconds.
if redis.call('GET', KEYS[2]) ~= ARGV[1] then
    return 0
end

if ARGV[2] == 'RELEASE' then
    return redis.call('DEL', KEYS[2])
end

local current = redis.call('GET', KEYS[1])
if ARGV[2] == 'ABSENT' then
    if current then
        return 0
    end
elseif ARGV[2] ~= 'MATCH' or current ~= ARGV[3] then
    return 0
end

redis.call('SET', KEYS[1], ARGV[4], 'EX', ARGV[5])
return 1
