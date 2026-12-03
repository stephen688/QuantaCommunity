-- 多维度固定窗口限流。
-- KEYS[1] 始终是旧格式的用户 key；IP/场景 key 按启用顺序追加。
-- ARGV: windowSeconds, userLimit, ipLimit, sceneLimit, ipEnabled, sceneEnabled。
-- 返回：allowed, remaining, retryAfterSeconds, rejectedDimensionCode。

local window = tonumber(ARGV[1])
local user_limit = tonumber(ARGV[2])
local ip_limit = tonumber(ARGV[3])
local scene_limit = tonumber(ARGV[4])
local ip_enabled = tonumber(ARGV[5]) == 1
local scene_enabled = tonumber(ARGV[6]) == 1

local user_count = redis.call('INCR', KEYS[1])
if user_count == 1 then
    redis.call('EXPIRE', KEYS[1], window)
end
local user_ttl = redis.call('TTL', KEYS[1])

local key_index = 2
local ip_key = nil
local scene_key = nil
if ip_enabled then
    ip_key = KEYS[key_index]
    key_index = key_index + 1
end
if scene_enabled then
    scene_key = KEYS[key_index]
end

local ip_count = 0
local ip_ttl = -1
if ip_enabled then
    local raw_ip_count = redis.call('GET', ip_key)
    if raw_ip_count ~= false then
        ip_count = tonumber(raw_ip_count)
    end
    ip_ttl = redis.call('TTL', ip_key)
end

local scene_count = 0
local scene_ttl = -1
if scene_enabled then
    local raw_scene_count = redis.call('GET', scene_key)
    if raw_scene_count ~= false then
        scene_count = tonumber(raw_scene_count)
    end
    scene_ttl = redis.call('TTL', scene_key)
end

-- 用户维度统计所有到达限流切面的尝试，因此先于共享额度判断递增。
local user_exceeded = user_count > user_limit
local ip_exceeded = ip_enabled and ip_count >= ip_limit
local scene_exceeded = scene_enabled and scene_count >= scene_limit

local reason = 0
if user_exceeded then
    reason = 1
elseif ip_exceeded then
    reason = 2
elseif scene_exceeded then
    reason = 3
end

local allowed = reason == 0
local retry_after = 0
if user_exceeded and user_ttl > retry_after then
    retry_after = user_ttl
end
if ip_exceeded and ip_ttl > retry_after then
    retry_after = ip_ttl
end
if scene_exceeded and scene_ttl > retry_after then
    retry_after = scene_ttl
end

if allowed then
    if ip_enabled then
        ip_count = redis.call('INCR', ip_key)
        if ip_count == 1 then
            redis.call('EXPIRE', ip_key, window)
        end
    end
    if scene_enabled then
        scene_count = redis.call('INCR', scene_key)
        if scene_count == 1 then
            redis.call('EXPIRE', scene_key, window)
        end
    end
end

local remaining = user_limit - user_count
if ip_enabled then
    local current_remaining = ip_limit - ip_count
    if current_remaining < remaining then
        remaining = current_remaining
    end
end
if scene_enabled then
    local current_remaining = scene_limit - scene_count
    if current_remaining < remaining then
        remaining = current_remaining
    end
end
if remaining < 0 then
    remaining = 0
end

if not allowed and retry_after < 1 then
    retry_after = 1
end

return {allowed and 1 or 0, remaining, retry_after, reason}
