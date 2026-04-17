import json
import hashlib
from app.redis_client import RedisWorker  # reuse same redis connection

class ImageCache:
    def __init__(self, redis):
        self.redis = redis
        self.prefix = "cache:image"

    def _key(self, image_hash: str) -> str:
        return f"{self.prefix}:{image_hash}"

    async def get(self, image_hash: str):
        data = await self.redis.get(self._key(image_hash))
        return json.loads(data) if data else None

    async def set(self, image_hash: str, result: dict, ttl: int = 86400):
        await self.redis.setex(self._key(image_hash), ttl, json.dumps(result))