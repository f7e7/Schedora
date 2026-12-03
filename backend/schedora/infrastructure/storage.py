import shutil
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import IO

import boto3

from schedora.application.storage import ObjectKey, ObjectStorage
from schedora.config import Settings


class LocalStorage:
    def __init__(self, directory: Path) -> None:
        self.directory = directory

    def put(self, key: ObjectKey, source: IO[bytes]) -> None:
        target = self.directory / key.path
        target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with TemporaryDirectory(dir=target.parent) as temp_directory:
            temp_path = Path(temp_directory) / "upload"
            with temp_path.open("wb") as temporary:
                temp_path.chmod(0o600)
                shutil.copyfileobj(source, temporary)
            temp_path.replace(target)

    def read(self, key: ObjectKey, destination: IO[bytes]) -> None:
        with (self.directory / key.path).open("rb") as source:
            shutil.copyfileobj(source, destination)

    def delete(self, key: ObjectKey) -> None:
        (self.directory / key.path).unlink(missing_ok=True)


class S3Storage:
    def __init__(self, settings: Settings, bucket: str) -> None:
        self.bucket = bucket
        self.client = boto3.client(
            "s3", endpoint_url=settings.s3_endpoint_url or None, region_name=settings.s3_region
        )

    def put(self, key: ObjectKey, source: IO[bytes]) -> None:
        self.client.upload_fileobj(source, self.bucket, key.path)

    def read(self, key: ObjectKey, destination: IO[bytes]) -> None:
        self.client.download_fileobj(self.bucket, key.path, destination)

    def delete(self, key: ObjectKey) -> None:
        self.client.delete_object(Bucket=self.bucket, Key=key.path)


def create_storage(settings: Settings) -> ObjectStorage:
    if settings.storage_driver == "s3" and settings.s3_bucket:
        return S3Storage(settings, settings.s3_bucket)
    return LocalStorage(settings.storage_directory)
