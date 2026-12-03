from typing import cast
from uuid import UUID

from redis import Redis
from redis.exceptions import RedisError

from schedora.application.identity import IdentityError, digest

_INCREMENT = """
local count = redis.call('INCR', KEYS[1])
if count == 1 then
    redis.call('EXPIRE', KEYS[1], ARGV[1])
end
return count
"""


class IdentityLimiter:
    def __init__(self, redis: Redis) -> None:
        self.redis = redis

    def enforce(
        self,
        action: str,
        subject: str,
        limit: int,
        *,
        tenant_id: UUID | None = None,
    ) -> None:
        namespace = str(tenant_id) if tenant_id else "global"
        key = f"schedora:limits:v1:{namespace}:{action}:{digest(subject)}"
        try:
            count = cast(int, self.redis.eval(_INCREMENT, 1, key, 60))
        except RedisError:
            raise IdentityError(503, "identity_protection_unavailable") from None
        if count > limit:
            raise IdentityError(429, "rate_limit_exceeded")
