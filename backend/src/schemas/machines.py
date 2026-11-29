from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from src.domain.codebook import MAX_CODES
from src.domain.contract import Observation, Parameters
from src.enums import Source, VersionStatus


TAG = r"^[A-Za-z0-9._-]+$"
CODE = Field(ge=1, le=MAX_CODES)


class MachineInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=3, max_length=120, pattern=r"^[^/\\]+$")


class MachineItem(BaseModel):
    id: UUID
    name: str
    current_version: UUID | None
    created_at: datetime


class SlotView(BaseModel):
    code: int
    state: str
    center: dict[str, float] | None
    center_version: UUID | None
    occupancy: int
    last_label_no: int
    first_label_no: int | None
    stop_last_label: int | None
    stop_source: Source | None


class MachineDetail(MachineItem):
    slots: list[SlotView]


class VersionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    dataset_id: UUID
    parameters: Parameters = Parameters()


class VersionItem(BaseModel):
    id: UUID
    machine_id: UUID
    status: VersionStatus
    basis_version: UUID | None
    gate_value: float
    gate_eligible: bool
    radius: float
    retained_codes: list[int]
    filled_codes: list[int]
    empty_codes: list[int]
    confirmed_empty_codes: list[int]
    failure: str | None
    created_at: datetime
    installed_at: datetime | None


class VersionDetail(VersionItem):
    dataset_id: UUID
    dataset_sha256: str
    codebook: list[dict[str, Any]]


class LabelInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    observation: Observation
    source: Source = Source.ONLINE


class LabelBatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    labels: list[LabelInput] = Field(min_length=1, max_length=500)


class LabelItem(BaseModel):
    machine_id: UUID
    code: int
    occupancy: int
    label_no: int
    observation: dict[str, Any]
    center: dict[str, float]
    decision: str
    source: Source
    verified: bool
    recorded_at: datetime
    verified_at: datetime | None


class LabelResult(BaseModel):
    machine_id: UUID
    code: int
    occupancy: int
    first_label: int
    last_label: int
    items: list[LabelItem]


class ReleaseView(BaseModel):
    machine_id: UUID
    code: int
    released: bool
    reason: str | None
    just_released: bool = False
    collected: int
    verified: int
    stopped_last_label: int | None
    missing: list[int] | None = None
    unverified: list[int] | None = None


class VerifyResult(BaseModel):
    machine_id: UUID
    code: int
    verified: list[int]
    release: ReleaseView


class VerifyInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    labels: list[int] = Field(min_length=1, max_length=500)


class StopInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    last_label: int = Field(ge=1)
    source: Source = Source.ONLINE


class StopResult(BaseModel):
    machine_id: UUID
    code: int
    stop: dict[str, Any]
    release: ReleaseView
