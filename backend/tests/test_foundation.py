from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from io import BytesIO
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from hypothesis import given
from hypothesis import strategies as st
from openpyxl import Workbook, load_workbook
from ortools.sat.python import cp_model
from pydantic import ValidationError

from schedora.application.storage import ObjectKey
from schedora.config import Settings
from schedora.domains.calendar.local_time import academic_time_to_utc
from schedora.domains.knowledge.inference import Derivation, Fact, infer
from schedora.infrastructure.storage import LocalStorage, create_storage


def test_job_limits_and_timezone_configuration(settings: Settings) -> None:
    values = settings.model_dump()
    with pytest.raises(ValidationError, match="soft limit"):
        Settings(**(values | {"job_soft_limit_seconds": 50}))
    with pytest.raises(ValidationError, match="IANA time zone"):
        Settings(**(values | {"default_academic_timezone": "Bad/Campus"}))
    with pytest.raises(ValidationError, match="requires a bucket"):
        Settings(**(values | {"storage_driver": "s3"}))
    with pytest.raises(ValidationError, match=r"use a postgresql\+psycopg URL") as error:
        Settings(**(values | {"database_url": "not-a-url-with-sensitive-content"}))
    assert "sensitive-content" not in str(error.value)


@given(st.dates(min_value=date(2000, 1, 1), max_value=date(2099, 12, 31)), st.times())
def test_utc_academic_dates_round_trip(day: date, clock: time) -> None:
    assert academic_time_to_utc(day, clock, ZoneInfo("UTC")) == datetime.combine(day, clock, UTC)


def test_dst_gap_and_fold_are_explicit() -> None:
    zone = ZoneInfo("America/New_York")
    with pytest.raises(ValueError, match="does not exist"):
        academic_time_to_utc(date(2026, 3, 8), time(2, 30), zone)
    day = date(2026, 11, 1)
    with pytest.raises(ValueError, match="ambiguous"):
        academic_time_to_utc(day, time(1, 30), zone)
    assert academic_time_to_utc(day, time(1, 30), zone, fold=0).hour == 5
    assert academic_time_to_utc(day, time(1, 30), zone, fold=1).hour == 6


@dataclass
class FixtureRule:
    rule_id: str
    premise: Fact
    conclusion: Fact
    version: str = "1"

    def evaluate(self, facts: frozenset[Fact]) -> Iterable[Derivation]:
        if self.premise in facts:
            yield Derivation(self.conclusion, (self.premise,))


def test_inference_converges_with_versioned_evidence() -> None:
    initial = Fact("seed", "one", "true")
    derived = Fact("intermediate", "one", "true")
    final = Fact("end", "one", "true")
    rules = [FixtureRule("b", initial, derived), FixtureRule("a", derived, final)]
    result = infer([initial], rules)
    assert result.facts == frozenset({initial, derived, final})
    assert [(step.rule_id, step.rule_version) for step in result.steps] == [("b", "1"), ("a", "1")]
    assert result.steps[1].derivation.evidence == (derived,)
    with pytest.raises(RuntimeError, match="pass limit"):
        infer([initial], rules, max_passes=1)


def test_local_storage_keeps_tenant_objects_separate(tmp_path: Path) -> None:
    storage = LocalStorage(tmp_path)
    object_id = uuid4()
    key = ObjectKey(uuid4(), object_id)
    storage.put(key, BytesIO(b"payload"))
    destination = BytesIO()
    storage.read(key, destination)
    assert destination.getvalue() == b"payload"
    with pytest.raises(FileNotFoundError):
        storage.read(ObjectKey(uuid4(), object_id), BytesIO())
    storage.delete(ObjectKey(uuid4(), object_id))
    storage.read(key, BytesIO())
    storage.delete(key)
    with pytest.raises(FileNotFoundError):
        storage.read(key, BytesIO())


def test_s3_storage_uses_tenant_prefix_and_configured_endpoint(settings: Settings) -> None:
    key = ObjectKey(uuid4(), uuid4())
    endpoint = "https://objects.example.test"
    s3_settings = Settings(
        **(
            settings.model_dump()
            | {"storage_driver": "s3", "s3_bucket": "test-objects", "s3_endpoint_url": endpoint}
        )
    )
    source, destination = BytesIO(b"payload"), BytesIO()
    with patch("schedora.infrastructure.storage.boto3.client") as client:
        storage = create_storage(s3_settings)
        storage.put(key, source)
        storage.read(key, destination)
        storage.delete(key)
    client.assert_called_once_with("s3", endpoint_url=endpoint, region_name="us-east-1")
    client.return_value.upload_fileobj.assert_called_once_with(source, "test-objects", key.path)
    client.return_value.delete_object.assert_called_once_with(Bucket="test-objects", Key=key.path)
    client.return_value.download_fileobj.assert_called_once_with(
        "test-objects", key.path, destination
    )


def test_openpyxl_and_cp_sat_native_dependencies() -> None:
    workbook = Workbook()
    sheet = workbook.active
    assert sheet is not None
    sheet["A1"] = "Schedora"
    data = BytesIO()
    workbook.save(data)
    reopened = load_workbook(data)
    assert reopened.active is not None and reopened.active["A1"].value == "Schedora"

    model = cp_model.CpModel()
    choice = model.new_int_var(0, 2, "choice")
    model.maximize(choice)
    solver = cp_model.CpSolver()
    assert solver.solve(model) == cp_model.OPTIMAL
    assert solver.value(choice) == 2
