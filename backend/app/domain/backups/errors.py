"""What can go wrong with a backup, as a code that the app shows in the user's language."""


class BackupError(Exception):
    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code
        self.detail = detail[:500]
