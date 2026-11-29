"""Night-shift machine codebook: at most eight codes, one center per code.

A machine pastes one code per box; a box label carries the sensor signature and
the code number the floor used. Codes 1..8 are fixed per machine and shared
across the floor.

Publishing a version:

* occupied codes keep their old centers and are judged together with the refit
  ones, so a stale center cannot quietly inflate the share;
* empty codes are refilled from this shift's observations (BIRCH), largest
  microcluster first;
* the whole set must clear the original handoff gate ``frequent_signature_share
  >= 0.78``; otherwise no version is installed and the old one stays.

A machine reports that a code stopped being pasted together with its last label
number. Once every box label for that code (up to that number) is collected and
verified, the code is released and becomes empty again. Offline reports count
exactly like online ones. Releasing a code and installing a version may race:
the version is always confirmed against the empty codes read at install time.
Re-publishing with the same idempotency key re-reads the prior version instead
of occupying a code twice.
"""
from dataclasses import dataclass

import numpy as np

from src.domain.algorithm import CHANNELS, SCALES, SUPPORT_FLOOR, fit_codebook
from src.domain.decision import RULE as HANDOFF_RULE
from src.domain.numeric import number


MAX_CODES = 8
ALL_CODES = tuple(range(1, MAX_CODES + 1))
GATE_METRIC = HANDOFF_RULE["metric"]
GATE_FLOOR = HANDOFF_RULE["threshold"]


@dataclass(frozen=True)
class Slot:
    code: int
    occupied: bool
    center: dict | None


@dataclass(frozen=True)
class Candidate:
    codebook: list
    retained: list
    filled: list
    empty: list
    confirmed_empty: list
    gate_value: float
    gate_eligible: bool
    failure: str | None
    radius: float = 0.28
    basis_version: object = None


def _measured(rows):
    if not rows:
        return np.zeros((0, len(CHANNELS)))
    return np.asarray([[row[field] for field in CHANNELS] for row in rows], dtype=float) / SCALES


def _vector(center):
    return np.asarray([center[field] for field in CHANNELS], dtype=float) / SCALES


def _units(vector):
    return {field: number(float(vector[i] * SCALES[i])) for i, field in enumerate(CHANNELS)}


def distinct_signatures(rows):
    if not rows:
        return 0
    return int(len(np.unique(_measured(rows), axis=0)))


def assign(points, centers, codes, radius):
    """Nearest-center assignment and the matched/review decision per point."""
    if len(points) == 0:
        return np.zeros(0, dtype=int), np.zeros(0), np.zeros(0, dtype=int)
    matrix_centers = np.vstack([centers[code] for code in codes])
    distances = np.sqrt(((points[:, None, :] - matrix_centers[None, :, :]) ** 2).sum(axis=2))
    nearest = distances.argmin(axis=1)
    nearest_distance = distances[np.arange(len(points)), nearest]
    support = np.bincount(nearest, minlength=len(codes))[nearest]
    return nearest, nearest_distance, support


def gate(rows, centers, radius):
    """The original handoff gate over the whole machine codebook."""
    if not centers or not rows:
        return 0.0, False
    codes = sorted(centers)
    nearest, nearest_distance, support = assign(_measured(rows), centers, codes, radius)
    scarce_or_remote = (support < SUPPORT_FLOOR) | (nearest_distance > radius * 1.5)
    share = float(np.mean(~scarce_or_remote))
    return number(share), bool(len(codes) >= 2 and share >= GATE_FLOOR)


def build(slots, rows, radius, basis_version=None):
    """Fit a candidate version from slots read under the machine lock.

    The caller passes the slot rows exactly as read at publish confirmation, so
    a concurrent release has already emptied its code and a concurrent install
    has already occupied its codes. Whatever is empty then is refit from this
    shift's observations; whatever is occupied keeps its center verbatim.
    """
    retained = sorted(s.code for s in slots if s.occupied)
    empty = sorted(s.code for s in slots if not s.occupied)
    centers = {slot.code: _vector(slot.center) for slot in slots if slot.occupied}

    if empty:
        if distinct_signatures(rows) < 3:
            return _candidate(centers, retained, [], ALL_CODES, empty, 0.0, False,
                              "At least three distinct handling signatures are needed to refit empty codes.",
                              radius, basis_version)
        subclusters = fit_codebook(_measured(rows), radius)
        points = _measured(rows)
        nearest = np.argmin(((points[:, None, :] - subclusters[None, :, :]) ** 2).sum(axis=2), axis=1)
        counts = np.bincount(nearest, minlength=len(subclusters))
        order = sorted(range(len(subclusters)), key=lambda i: (-int(counts[i]), *subclusters[i]))
        filled = []
        for code, index in zip(empty, order):
            if code in centers:
                continue
            centers[code] = subclusters[index]
            filled.append(code)
    else:
        filled = []

    if not centers:
        return _candidate({}, retained, [], ALL_CODES, empty, 0.0, False,
                          "No code center is available to publish a version.", radius, basis_version)

    gate_value, gate_eligible = gate(rows, centers, radius)
    remaining_empty = [code for code in ALL_CODES if code not in centers]
    failure = None
    if not gate_eligible:
        failure = (f"The whole codebook reached {GATE_METRIC}={gate_value:.6f}; "
                   f"the original gate is {GATE_FLOOR:.2f}, so the old version stays installed.")
    return _candidate(centers, retained, sorted(filled), remaining_empty, empty, gate_value, gate_eligible,
                      failure, radius, basis_version)


def _candidate(centers, retained, filled, empty, confirmed_empty, gate_value, eligible, failure,
               radius=0.28, basis_version=None):
    return Candidate(
        codebook=[{"code": code, "center": _units(centers[code])} for code in sorted(centers)],
        retained=retained, filled=filled, empty=sorted(empty), confirmed_empty=sorted(confirmed_empty),
        gate_value=gate_value, gate_eligible=eligible, failure=failure,
        radius=radius, basis_version=basis_version,
    )


def label_score(observation, center, radius):
    """Judge one box label against the center for the code it was pasted under."""
    distance = float(np.sqrt(((np.asarray([observation[field] for field in CHANNELS], dtype=float) / SCALES
                               - _vector(center)) ** 2).sum()))
    return number(distance), ("matched" if distance <= radius * 1.5 else "review")

