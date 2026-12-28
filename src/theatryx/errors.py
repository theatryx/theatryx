class MissionError(Exception):
    """An error that SDK and CLI callers can handle without parsing text."""

    def __init__(self, code: str, message: str, location: str = "") -> None:
        super().__init__(message)
        self.code = code
        self.location = location

    def as_dict(self) -> dict[str, str]:
        return {"code": self.code, "location": self.location, "message": str(self)}
