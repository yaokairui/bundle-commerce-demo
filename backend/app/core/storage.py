from __future__ import annotations

import uuid
from pathlib import Path
from typing import Protocol

from app.config import get_settings


class StorageBackend(Protocol):
    async def save_image(self, filename: str, content: bytes) -> str: ...


class LocalStorageBackend:
    """本地文件存储，返回 /uploads/... 路径；后续可扩展为阿里云 OSS。"""

    ALLOWED_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".gif"}

    def __init__(self, upload_dir: str) -> None:
        self._base = Path(upload_dir)
        self._base.mkdir(parents=True, exist_ok=True)

    async def save_image(self, filename: str, content: bytes) -> str:
        ext = Path(filename or "img.png").suffix.lower()
        if ext not in self.ALLOWED_EXTS:
            raise ValueError("仅支持 jpg/jpeg/png/webp/gif 格式图片")
        if len(content) > 5 * 1024 * 1024:
            raise ValueError("图片大小不能超过 5MB")
        new_name = f"{uuid.uuid4().hex}{ext}"
        target = self._base / new_name
        target.write_bytes(content)
        return f"/uploads/{new_name}"


def get_storage() -> StorageBackend:
    return LocalStorageBackend(get_settings().upload_dir)


MAX_PAYMENT_PROOF_BYTES = 5 * 1024 * 1024


def validate_payment_proof(filename: str, content: bytes) -> None:
    if len(content) > MAX_PAYMENT_PROOF_BYTES:
        raise ValueError("付款截图大小不能超过 5MB")

    ext = Path(filename).suffix.lower()
    if ext in (".jpg", ".jpeg"):
        matching_image = content.startswith(b"\xff\xd8\xff")
    elif ext == ".png":
        matching_image = content.startswith(b"\x89PNG\r\n\x1a\n")
    elif ext == ".webp":
        matching_image = content.startswith(b"RIFF") and content[8:12] == b"WEBP"
    else:
        raise ValueError("付款截图仅支持 JPEG、PNG 或 WebP 图片")
    if not matching_image:
        raise ValueError("付款截图的内容与文件格式不符")
