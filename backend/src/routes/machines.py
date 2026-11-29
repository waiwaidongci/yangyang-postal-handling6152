from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Response

from src.cache import write_allowed
from src.enums import Role
from src.errors import Problem
from src.principal import current_user, require
from src.schemas.machines import (
    LabelBatch, LabelItem, LabelResult, MachineDetail, MachineInput, MachineItem, ReleaseView,
    StopInput, StopResult, VerifyInput, VerifyResult, VersionDetail, VersionInput, VersionItem,
)
from src.services import machines


router = APIRouter(prefix="/machines", tags=["Sorting machines"])


@router.post("", response_model=MachineItem, status_code=201)
def create(data: MachineInput, user=Depends(require(Role.ANALYST))):
    if not write_allowed(f"machine:{user['id']}", 12):
        raise Problem(429, "machine_limited", "Machine quota reached.")
    return machines.create_machine(data, user["id"])


@router.get("", response_model=list[MachineItem])
def list_machines(
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
    offset: Annotated[int, Query(ge=0)] = 0,
    _user=Depends(current_user),
):
    return machines.list_machines(limit, offset)


@router.get("/{machine_id}", response_model=MachineDetail)
def detail(machine_id: UUID, _user=Depends(current_user)):
    return machines.detail(machine_id)


@router.post("/{machine_id}/versions", response_model=VersionItem)
def publish(
    machine_id: UUID,
    data: VersionInput,
    response: Response,
    key: Annotated[str | None, Header(alias="Idempotency-Key", min_length=1, max_length=96)] = None,
    user=Depends(require(Role.ANALYST)),
):
    if not write_allowed(f"publish:{user['id']}", 30):
        raise Problem(429, "publish_limited", "Publish quota reached.")
    version, created = machines.publish(machine_id, data, user["id"], key)
    response.status_code = 201 if created else 200
    return version


@router.get("/{machine_id}/versions", response_model=list[VersionItem])
def list_versions(
    machine_id: UUID,
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
    offset: Annotated[int, Query(ge=0)] = 0,
    _user=Depends(current_user),
):
    return machines.list_versions(machine_id, limit, offset)


@router.get("/{machine_id}/versions/{version_id}", response_model=VersionDetail)
def version_detail(machine_id: UUID, version_id: UUID, _user=Depends(current_user)):
    return machines.version_detail(machine_id, version_id)


@router.post("/{machine_id}/codes/{code}/labels", response_model=LabelResult, status_code=201)
def record_labels(machine_id: UUID, code: int, data: LabelBatch, user=Depends(require(Role.ANALYST))):
    if not write_allowed(f"label:{user['id']}", 120):
        raise Problem(429, "label_limited", "Label quota reached.")
    return machines.record_labels(machine_id, code, data, user["id"])


@router.post("/{machine_id}/codes/{code}/verify", response_model=VerifyResult)
def verify_labels(machine_id: UUID, code: int, data: VerifyInput, user=Depends(require(Role.REVIEWER))):
    if not write_allowed(f"verify:{user['id']}", 120):
        raise Problem(429, "verify_limited", "Verify quota reached.")
    return machines.verify_labels(machine_id, code, data, user["id"])


@router.post("/{machine_id}/codes/{code}/stop", response_model=StopResult)
def report_stop(machine_id: UUID, code: int, data: StopInput, user=Depends(require(Role.ANALYST))):
    if not write_allowed(f"stop:{user['id']}", 120):
        raise Problem(429, "stop_limited", "Stop quota reached.")
    return machines.report_stop(machine_id, code, data, user["id"])


@router.get("/{machine_id}/codes/{code}/release", response_model=ReleaseView)
def release_status(machine_id: UUID, code: int, _user=Depends(current_user)):
    return machines.release_status(machine_id, code)


@router.get("/{machine_id}/labels", response_model=list[LabelItem])
def labels(
    machine_id: UUID,
    code: Annotated[int | None, Query(ge=1, le=8)] = None,
    _user=Depends(current_user),
):
    return machines.labels_of(machine_id, code)
