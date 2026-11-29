from enum import StrEnum


class Role(StrEnum):
    ANALYST = "analyst"
    REVIEWER = "reviewer"
    READER = "reader"


class RunState(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


class Verdict(StrEnum):
    APPROVE = "approve"
    REJECT = "reject"


class Source(StrEnum):
    """How a machine's label or stop report reached the floor ledger."""

    ONLINE = "online"
    OFFLINE = "offline"


class VersionStatus(StrEnum):
    INSTALLED = "installed"
    REJECTED = "rejected"
    SUPERSEDED = "superseded"
