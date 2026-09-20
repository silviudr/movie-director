"""Adapter faults, distinguished by what the caller should do about them.

The split matters more than it looks: a `VllmRequestError` means try again later, while a
`SchemaValidationError` means ask differently. Phase 6's re-ask loop branches on exactly
this, which is why the schema error carries feedback rather than only a description.
"""

from __future__ import annotations

from movie_director.pipeline.errors import PipelineError

__all__ = [
    "AdapterError",
    "FfmpegError",
    "GeneratorError",
    "GeneratorExitError",
    "GeneratorOutputError",
    "GeneratorTimeoutError",
    "SchemaValidationError",
    "VllmRequestError",
    "VllmResponseError",
]


class AdapterError(PipelineError):
    """Base class for every adapter fault."""


class VllmRequestError(AdapterError):
    """The endpoint could not be reached, or kept failing, after every permitted attempt."""

    def __init__(
        self,
        role: str,
        url: str,
        attempts: int,
        *,
        status_code: int | None = None,
        detail: str = "",
    ) -> None:
        self.role = role
        self.url = url
        self.attempts = attempts
        self.status_code = status_code
        status = f" (HTTP {status_code})" if status_code is not None else ""
        suffix = f": {detail}" if detail else ""
        super().__init__(
            f"vLLM role {role!r} at {url} failed after {attempts} attempt(s){status}{suffix}"
        )


class VllmResponseError(AdapterError):
    """The reply was not a usable chat completion at all."""

    def __init__(self, role: str, detail: str) -> None:
        self.role = role
        super().__init__(f"vLLM role {role!r} returned an unusable response: {detail}")


class SchemaValidationError(AdapterError):
    """The model answered, but not with what was asked for.

    Deliberately not named after any one server: this is part of the `ChatClient` contract, and
    stages branch on it. A Director that caught a vLLM-specific class would be coupled to vLLM
    through its error handling, which is the coupling Principle 5 exists to prevent. The transport
    errors above stay vLLM-flavoured because only the vLLM client raises them and nothing branches
    on them.

    Retrying this unchanged would waste tokens: the request needs to change. `feedback` is written
    to be handed straight back to the model.
    """

    def __init__(self, role: str, schema_name: str, raw_content: str, feedback: str) -> None:
        self.role = role
        self.schema_name = schema_name
        self.raw_content = raw_content
        self.feedback = feedback
        super().__init__(
            f"vLLM role {role!r} returned content that does not satisfy {schema_name}: {feedback}"
        )


class GeneratorError(AdapterError):
    """The video generator did not produce a usable clip."""


class GeneratorExitError(GeneratorError):
    """The inference script exited non-zero."""

    def __init__(self, shot_id: str, returncode: int, stderr: str) -> None:
        self.shot_id = shot_id
        self.returncode = returncode
        self.stderr = stderr
        tail = stderr.strip().splitlines()[-20:]
        super().__init__(
            f"the generator exited {returncode} for shot {shot_id!r}. "
            f"stderr tail:\n" + "\n".join(tail)
        )


class GeneratorTimeoutError(GeneratorError):
    """The inference script outlived its timeout and was killed."""

    def __init__(self, shot_id: str, timeout_seconds: float) -> None:
        self.shot_id = shot_id
        self.timeout_seconds = timeout_seconds
        super().__init__(
            f"the generator exceeded {timeout_seconds:g}s for shot {shot_id!r} and was killed. "
            f"Raise generator.timeout_seconds if long renders are expected."
        )


class GeneratorOutputError(GeneratorError):
    """The script exited cleanly but wrote nothing."""

    def __init__(self, shot_id: str, expected: str) -> None:
        self.shot_id = shot_id
        self.expected = expected
        super().__init__(
            f"the generator exited cleanly for shot {shot_id!r} but produced no file at "
            f"{expected}. The inference script must write its clip to the path given in the job."
        )


class FfmpegError(AdapterError):
    """An ffmpeg or ffprobe invocation failed."""

    def __init__(self, command: str, returncode: int, stderr: str) -> None:
        self.command = command
        self.returncode = returncode
        self.stderr = stderr
        tail = stderr.strip().splitlines()[-10:]
        super().__init__(f"{command} exited {returncode}. stderr tail:\n" + "\n".join(tail))
