from __future__ import annotations

from types import TracebackType
from typing import Any, Protocol


class DBConnection(Protocol):
    def execute(
        self, query: str, params: Any | None = None, script: str | None = None
    ) -> Any: ...

    def close(self) -> None: ...

    def __enter__(self) -> DBConnection: ...

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> bool | None: ...
