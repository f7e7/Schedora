from dataclasses import dataclass
from typing import IO, Protocol
from uuid import UUID


@dataclass(frozen=True)
class ObjectKey:
    tenant_id: UUID
    object_id: UUID

    @property
    def path(self) -> str:
        return f"{self.tenant_id}/{self.object_id}"


class ObjectStorage(Protocol):
    def put(self, key: ObjectKey, source: IO[bytes]) -> None: ...

    def read(self, key: ObjectKey, destination: IO[bytes]) -> None: ...

    def delete(self, key: ObjectKey) -> None: ...
