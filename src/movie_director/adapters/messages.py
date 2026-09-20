"""Chat messages, including the multimodal form the Evaluator needs from Phase 9."""

from __future__ import annotations

import base64
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

__all__ = ["ImageContent", "Message", "image_from_bytes"]

Role = Literal["system", "user", "assistant"]


class ImageContent(BaseModel):
    """An image reference: an http(s) URL, or an inline `data:` URI."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    url: str = Field(min_length=1)


def image_from_bytes(data: bytes, media_type: str = "image/png") -> ImageContent:
    """Inline raw image bytes as a `data:` URI.

    Keyframes are extracted to local files, which no server can fetch by URL, so they travel inline.
    """
    encoded = base64.b64encode(data).decode("ascii")
    return ImageContent(url=f"data:{media_type};base64,{encoded}")


class Message(BaseModel):
    """One chat turn."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    role: Role
    content: str
    images: tuple[ImageContent, ...] = ()

    def to_payload(self) -> dict[str, Any]:
        """Render for the OpenAI chat API.

        Text-only messages keep a plain string body. Servers vary in how well they accept a
        single-element content-part array for text, and the plain form is universally understood.
        """
        if not self.images:
            return {"role": self.role, "content": self.content}
        parts: list[dict[str, Any]] = [{"type": "text", "text": self.content}]
        parts.extend({"type": "image_url", "image_url": {"url": i.url}} for i in self.images)
        return {"role": self.role, "content": parts}
