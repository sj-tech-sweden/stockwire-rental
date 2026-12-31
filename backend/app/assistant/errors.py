"""Errors that the assistant may show to the user, the model and other apps."""


class AssistantError(Exception):
    """``message`` is written for the reader.

    Show only that, and never the text of another exception: it can hold SQL, data or addresses.
    """

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message
