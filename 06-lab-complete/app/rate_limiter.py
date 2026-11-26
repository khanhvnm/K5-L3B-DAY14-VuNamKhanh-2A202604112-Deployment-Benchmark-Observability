"""
Rate limiting: sliding window 60 giây bằng Redis sorted set.

State nằm trong Redis nên mọi worker / instance dùng chung và còn sau khi restart.
"""
import hashlib
import time
import uuid

from fastapi import HTTPException

from app.config import settings
from app.redis_client import r

WINDOW_SECONDS = 60

# Xoá cũ → đếm → thêm mới trong một script Lua để atomic giữa nhiều worker.
# Trả về 0 nếu cho qua, ngược lại là số mili-giây phải chờ.
_SLIDING_WINDOW = """
local now = tonumber(ARGV[1])
local window = tonumber(ARGV[2])
redis.call('ZREMRANGEBYSCORE', KEYS[1], '-inf', now - window)
if redis.call('ZCARD', KEYS[1]) >= tonumber(ARGV[3]) then
  local oldest = redis.call('ZRANGE', KEYS[1], 0, 0, 'WITHSCORES')
  if oldest[2] then
    return math.max(1, tonumber(oldest[2]) + window - now)
  end
  return window
end
redis.call('ZADD', KEYS[1], now, ARGV[4])
redis.call('PEXPIRE', KEYS[1], window)
return 0
"""


def check_rate_limit(key: str) -> None:
    """Vượt RATE_LIMIT_PER_MINUTE request trong 60 giây → 429."""
    # Không lưu API key thô vào Redis
    bucket = "ratelimit:" + hashlib.sha256(key.encode()).hexdigest()[:16]
    now_ms = int(time.time() * 1000)
    wait_ms = r.eval(_SLIDING_WINDOW, 1, bucket, now_ms, WINDOW_SECONDS * 1000,
                     settings.rate_limit_per_minute, uuid.uuid4().hex)
    if wait_ms:
        retry_after = (int(wait_ms) + 999) // 1000
        raise HTTPException(
            status_code=429,
            detail="Rate limit exceeded",
            headers={"Retry-After": str(retry_after)},
        )
