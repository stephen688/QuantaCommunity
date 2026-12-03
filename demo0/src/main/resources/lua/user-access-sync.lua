-- KEYS: login, ban marker, applied outbox sequence, follower rank
-- ARGV: outbox sequence, current account status, latest ban sequence (or 0), user id
local function greater(a, b)
    -- Outbox BIGINT 用十进制字符串比较，Lua 的 double 不足以表示所有顺序号。
    return #a > #b or (#a == #b and a > b)
end

local applied = redis.call('GET', KEYS[3]) or '0'
if not greater(ARGV[1], applied) then
    return 0
end

local banned = ARGV[2] == '1'
if banned or greater(ARGV[3], applied) then
    -- 有可能类型错误的排行命令放在令牌变更之前。
    redis.call('ZREM', KEYS[4], ARGV[4])
    redis.call('DEL', KEYS[1])
end
if banned then
    redis.call('SET', KEYS[2], '1')
else
    redis.call('DEL', KEYS[2])
end
redis.call('SET', KEYS[3], ARGV[1])
return 1
