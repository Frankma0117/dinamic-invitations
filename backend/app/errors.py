"""HTTP error with a machine-readable `code` next to the Spanish `detail` (the front reads both)."""
from fastapi import HTTPException


class ApiError(HTTPException):
    def __init__(self, status: int, detail: str, code: str):
        super().__init__(status, detail)
        self.code = code
