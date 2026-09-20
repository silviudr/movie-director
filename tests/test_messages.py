"""Message rendering, including the multimodal form the Evaluator needs from Phase 9."""

import base64

import pytest
from pydantic import ValidationError

from movie_director.adapters import ImageContent, Message, image_from_bytes


def test_text_only_message_keeps_a_plain_string_body() -> None:
    """Plain strings are universally understood; content-part arrays for text are not."""
    payload = Message(role="user", content="describe the frame").to_payload()
    assert payload == {"role": "user", "content": "describe the frame"}


def test_message_with_images_becomes_content_parts() -> None:
    message = Message(
        role="user",
        content="does this match the reference?",
        images=(ImageContent(url="https://example.test/a.png"),),
    )
    payload = message.to_payload()
    assert payload["role"] == "user"
    assert payload["content"][0] == {"type": "text", "text": "does this match the reference?"}
    assert payload["content"][1] == {
        "type": "image_url",
        "image_url": {"url": "https://example.test/a.png"},
    }


def test_several_images_are_all_carried() -> None:
    message = Message(
        role="user",
        content="compare these keyframes",
        images=tuple(ImageContent(url=f"https://example.test/{n}.png") for n in range(3)),
    )
    parts = message.to_payload()["content"]
    assert len(parts) == 4  # one text part plus three images


def test_image_from_bytes_round_trips() -> None:
    raw = b"\x89PNG\r\n\x1a\n fake pixels"
    image = image_from_bytes(raw)
    prefix = "data:image/png;base64,"
    assert image.url.startswith(prefix)
    assert base64.b64decode(image.url.removeprefix(prefix)) == raw


def test_image_from_bytes_honours_media_type() -> None:
    assert image_from_bytes(b"x", "image/jpeg").url.startswith("data:image/jpeg;base64,")


def test_message_is_frozen() -> None:
    message = Message(role="user", content="x")
    with pytest.raises(ValidationError):
        message.content = "y"


def test_unknown_role_is_rejected() -> None:
    with pytest.raises(ValidationError):
        Message(role="narrator", content="x")  # type: ignore[arg-type]
