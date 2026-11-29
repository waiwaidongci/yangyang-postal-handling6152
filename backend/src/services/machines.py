"""Machine codebook lifecycle: create machines, publish versions, record and
verify box labels, report stops and release codes.

Every mutation on one machine first takes its row lock, so publishing,
releasing and label entry are serialized per machine. Publishing reads the
slots at the moment it confirms the install, so a release that lands first is
seen as empty and refit, and a release that lands after is judged against the
version that was actually installed.
"""
from src.database import pool
from src.domain import codebook
from src.domain.contract import Parameters
from src.errors import Problem
from src.models import audit, datasets, machines


def _machine_or_404(conn, machine_id):
    machine = machines.get_machine(conn, machine_id)
    if machine is None:
        raise Problem(404, "machine_missing", "Sorting machine was not found.")
    return machine


def create_machine(data, actor_id):
    with pool.connection() as conn:
        machine, created = machines.create_machine(conn, data.name, actor_id)
        if created:
            audit.record(conn, actor_id, "machine.created", machine["id"], {"name": data.name})
        return machine


def list_machines(limit, offset):
    with pool.connection() as conn:
        return machines.list_machines(conn, limit, offset)


def detail(machine_id):
    with pool.connection() as conn:
        machine = _machine_or_404(conn, machine_id)
        slots = machines.slots(conn, machine_id)
    return {**machine, "slots": slots}


def publish(machine_id, data, actor_id, key):
    """Publish a new codebook version for one machine.

    Idempotent on ``(machine, key)``: a retried publish re-reads the original
    version and never occupies a code twice. Occupied codes keep their old
    centers; empty codes are refit from the dataset. The whole set must clear
    the original gate or no version is installed.
    """
    with pool.connection() as conn:
        machine = machines.get_machine(conn, machine_id, lock=True)
        if machine is None:
            raise Problem(404, "machine_missing", "Sorting machine was not found.")
        if key is not None:
            existing = machines.version_by_key(conn, machine_id, key)
            if existing is not None:
                if existing["dataset_id"] != data.dataset_id:
                    raise Problem(409, "request_key_conflict", "Use a different idempotency key for this dataset.")
                return existing, False
        dataset = datasets.retrieve(conn, data.dataset_id)
        if dataset is None:
            raise Problem(404, "dataset_missing", "Observation batch was not found.")
        parameters = Parameters.model_validate(data.parameters)
        slot_rows = machines.slots(conn, machine_id)
        slots = [codebook.Slot(code=row["code"], occupied=row["state"] == "occupied",
                               center=row["center"]) for row in slot_rows]
        candidate = codebook.build(slots, dataset["rows"], parameters.radius,
                                   basis_version=machine["current_version"])
        installed = candidate.gate_eligible
        if installed:
            machines.retire_installed(conn, machine_id)
        version = machines.insert_version(conn, machine_id, key, candidate, dataset, actor_id, installed)
        if installed:
            machines.pin_filled(conn, machine_id, version["id"], candidate.codebook, candidate.filled)
        audit.record(conn, actor_id, "codebook.installed" if installed else "codebook.rejected",
                     machine_id, {"version": str(version["id"]), "gate_value": candidate.gate_value,
                                  "retained": candidate.retained, "filled": candidate.filled})
    return version, True


def list_versions(machine_id, limit, offset):
    with pool.connection() as conn:
        _machine_or_404(conn, machine_id)
        return machines.versions(conn, machine_id, limit, offset)


def version_detail(machine_id, version_id):
    with pool.connection() as conn:
        _machine_or_404(conn, machine_id)
        record = machines.version(conn, version_id)
    if record is None or record["machine_id"] != machine_id:
        raise Problem(404, "version_missing", "Codebook version was not found for this machine.")
    return record


def _slot_or_404(conn, machine_id, code):
    if not 1 <= code <= codebook.MAX_CODES:
        raise Problem(422, "invalid_code", "Codes run from 1 to 8.")
    slot = machines.slot(conn, machine_id, code)
    if slot is None:
        raise Problem(404, "code_missing", "Code 1-8 was not found on this machine.")
    return slot


def record_labels(machine_id, code, data, actor_id):
    """Append consecutively numbered box labels for one code.

    Labels for a machine and code share one numbering sequence across
    occupancy changes. A label can only be pasted while its code is occupied;
    the center it was pasted under is copied onto the label so it keeps reading
    back its original judgment after the code is released or refit.
    """
    with pool.connection() as conn:
        machine = machines.get_machine(conn, machine_id, lock=True)
        if machine is None:
            raise Problem(404, "machine_missing", "Sorting machine was not found.")
        slot = _slot_or_404(conn, machine_id, code)
        if slot["state"] != "occupied":
            raise Problem(409, "code_empty", "This code is empty; paste only onto an occupied code.")
        current = machines.installed_version(conn, machine_id)
        radius = current["radius"] if current is not None else 0.28
        center = slot["center"]
        start = slot["last_label_no"] + 1
        created = []
        for offset, entry in enumerate(data.labels):
            label_no = start + offset
            observation = entry.observation.model_dump()
            _, decision = codebook.label_score(observation, center, radius)
            created.append(machines.record_label(
                conn, machine_id, code, slot["occupancy"], label_no, observation, center,
                decision, entry.source, actor_id,
            ))
        audit.record(conn, actor_id, "labels.recorded", machine_id,
                     {"code": code, "occupancy": slot["occupancy"],
                      "from": created[0]["label_no"], "to": created[-1]["label_no"]})
    return {"machine_id": machine_id, "code": code, "occupancy": slot["occupancy"],
            "first_label": created[0]["label_no"], "last_label": created[-1]["label_no"],
            "items": created}


def verify_labels(machine_id, code, data, actor_id):
    """Mark box labels as verified; releasing a code happens as soon as the
    stop report's labels are all collected and verified."""
    with pool.connection() as conn:
        machine = machines.get_machine(conn, machine_id, lock=True)
        if machine is None:
            raise Problem(404, "machine_missing", "Sorting machine was not found.")
        _slot_or_404(conn, machine_id, code)
        missing = [label_no for label_no in data.labels
                   if machines.label(conn, machine_id, code, label_no) is None]
        if missing:
            raise Problem(409, "label_missing", f"No such box label for this code: {missing}.")
        for label_no in data.labels:
            row = machines.label(conn, machine_id, code, label_no)
            machines.verify_label(conn, machine_id, code, row["occupancy"], label_no, actor_id)
        audit.record(conn, actor_id, "labels.verified", machine_id,
                     {"code": code, "labels": sorted(set(data.labels))})
        release = _release_locked(conn, machine_id, code, actor_id)
    return {"machine_id": machine_id, "code": code, "verified": sorted(set(data.labels)),
            "release": release}


def report_stop(machine_id, code, data, actor_id):
    """Machine reports a code stopped being pasted and its last label number.

    A stop is allowed whether the report arrives online or offline. It is only
    a report; release waits until every label up to that number is collected
    and verified.
    """
    with pool.connection() as conn:
        machine = machines.get_machine(conn, machine_id, lock=True)
        if machine is None:
            raise Problem(404, "machine_missing", "Sorting machine was not found.")
        slot = _slot_or_404(conn, machine_id, code)
        if slot["state"] != "occupied":
            raise Problem(409, "code_empty", "This code is empty; nothing to stop.")
        existing = machines.get_stop(conn, machine_id, code, slot["occupancy"])
        if existing is not None and existing["last_label"] != data.last_label:
            raise Problem(409, "stop_finalized", "This code already reported a different last label.")
        report = machines.set_stop(conn, machine_id, code, slot["occupancy"],
                                   data.last_label, data.source, actor_id)
        audit.record(conn, actor_id, "code.stopped", machine_id,
                     {"code": code, "last_label": data.last_label, "source": data.source.value})
        release = _release_locked(conn, machine_id, code, actor_id)
    return {"machine_id": machine_id, "code": code,
            "stop": {"last_label": report["last_label"], "source": report["source"],
                     "reported_at": report["reported_at"]},
            "release": release}


def _release_locked(conn, machine_id, code, actor_id):
    """Decide whether the code can be released; release it when it can.

    The caller already holds the machine row lock. A code releases only when a
    stop report names its last label, every expected label number from the
    first of this occupancy through that number has been collected, and all of
    them are verified. Only then does the code become empty and available for
    a later version to refit.
    """
    slot = machines.slot(conn, machine_id, code)
    if slot["state"] != "occupied":
        return _release_view(conn, machine_id, code, released=True, reason="already_empty")
    stop = machines.get_stop(conn, machine_id, code, slot["occupancy"])
    if stop is None:
        return _release_view(conn, machine_id, code, released=False, reason="stop_not_reported")
    labels = machines.occupancy_labels(conn, machine_id, code, slot["occupancy"])
    numbers = {row["label_no"] for row in labels}
    expected = list(range(slot["first_label_no"], stop["last_label"] + 1))
    missing = [n for n in expected if n not in numbers]
    unverified = [row["label_no"] for row in labels
                  if row["label_no"] <= stop["last_label"] and not row["verified"]]
    if missing:
        return _release_view(conn, machine_id, code, released=False, reason="labels_missing", missing=missing)
    if unverified:
        return _release_view(conn, machine_id, code, released=False, reason="labels_unverified",
                             unverified=unverified)
    view = _release_view(conn, machine_id, code, released=True, reason=None, just_released=True)
    machines.record_release(conn, machine_id, code, slot["occupancy"], stop["last_label"], actor_id)
    machines.release_slot(conn, machine_id, code)
    audit.record(conn, actor_id, "code.released", machine_id,
                 {"code": code, "occupancy": slot["occupancy"], "through": stop["last_label"]})
    return view


def _release_view(conn, machine_id, code, released, reason, just_released=False,
                  missing=None, unverified=None):
    slot = machines.slot(conn, machine_id, code)
    stop = machines.get_stop(conn, machine_id, code, slot["occupancy"]) if slot["state"] == "occupied" else None
    labels = machines.occupancy_labels(conn, machine_id, code, slot["occupancy"]) if slot["state"] == "occupied" else []
    through = stop["last_label"] if stop else None
    relevant = [row for row in labels if through is None or row["label_no"] <= through]
    return {"machine_id": machine_id, "code": code, "released": released, "reason": reason,
            "just_released": just_released, "collected": len(relevant),
            "verified": sum(1 for row in relevant if row["verified"]),
            "stopped_last_label": through, "missing": missing, "unverified": unverified}


def release_status(machine_id, code):
    """Read-only release view; never releases as a side effect of a GET."""
    with pool.connection() as conn:
        _machine_or_404(conn, machine_id)
        slot = _slot_or_404(conn, machine_id, code)
        if slot["state"] != "occupied":
            return _release_view(conn, machine_id, code, released=True, reason="already_empty")
        stop = machines.get_stop(conn, machine_id, code, slot["occupancy"])
        if stop is None:
            return _release_view(conn, machine_id, code, released=False, reason="stop_not_reported")
        labels = machines.occupancy_labels(conn, machine_id, code, slot["occupancy"])
        numbers = {row["label_no"] for row in labels}
        expected = list(range(slot["first_label_no"], stop["last_label"] + 1))
        missing = [n for n in expected if n not in numbers]
        unverified = [row["label_no"] for row in labels
                      if row["label_no"] <= stop["last_label"] and not row["verified"]]
        if missing:
            return _release_view(conn, machine_id, code, released=False, reason="labels_missing", missing=missing)
        if unverified:
            return _release_view(conn, machine_id, code, released=False, reason="labels_unverified",
                                 unverified=unverified)
        return _release_view(conn, machine_id, code, released=False, reason="ready_to_release")


def labels_of(machine_id, code=None):
    with pool.connection() as conn:
        _machine_or_404(conn, machine_id)
        if code is None:
            return machines.labels(conn, machine_id)
        _slot_or_404(conn, machine_id, code)
        return machines.labels_for(conn, machine_id, code)
