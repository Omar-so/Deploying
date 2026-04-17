import aiofiles
import os
from abc import ABC, abstractmethod

from app.config import settings

import cloudinary
from cloudinary import CloudinaryImage
import cloudinary.uploader
import cloudinary.api

# Import to format the JSON responses
# ==============================
import json


import aiofiles
import os
import asyncio
from abc import ABC, abstractmethod
from io import BytesIO

import cloudinary
import cloudinary.uploader


class CDNStrategy(ABC):
    @abstractmethod
    async def upload(self, data: bytes, filename: str) -> str:
        pass


class LocalCDNStrategy(CDNStrategy):
    def __init__(self, base_dir: str = "/tmp/cdn"):
        self.base_dir = base_dir
        os.makedirs(base_dir, exist_ok=True)

    async def upload(self, data: bytes, filename: str) -> str:
        path = os.path.join(self.base_dir, filename)
        async with aiofiles.open(path, "wb") as f:
            await f.write(data)
        return f"file://{path}"


class CloudinaryCDNStrategy(CDNStrategy):
    def __init__(self):
        cloudinary.config(
            cloud_name=settings.cloudinary_cloud_name,
            api_key= settings.cloudinary_api_key,
            api_secret= settings.cloudinary_api_secret,
            secure=True
        )

    async def upload(self, data: bytes, filename: str) -> str:
        loop = asyncio.get_event_loop()

        def _upload():
            return cloudinary.uploader.upload(
                BytesIO(data),              # ✅ correct way to pass bytes
                public_id=filename,         # file name (without extension issues)
                resource_type="auto",       # auto-detect (image, video, etc.)
                folder="my_app_uploads",    # optional but important
                overwrite=True
            )

        result = await loop.run_in_executor(None, _upload)
        return result["secure_url"]

def get_cdn_strategy(name: str) -> CDNStrategy:
    if name == "local":
        return LocalCDNStrategy()
    elif name == "s3":
        return S3CDNStrategy()
    elif name == "cloudinary":
        return CloudinaryCDNStrategy()
    else:
        raise ValueError(f"Unknown CDN strategy: {name}")