"""Create the three local accounts, deterministic observations and a demo
machine with one published codebook version, once."""
import json

from src.config import settings
from src.database import pool
from src.domain.contract import SAMPLE_FILE
from src.domain.fixture import sample_rows
from src.enums import Role
from src.models import datasets, users
from src.schemas.datasets import DatasetInput
from src.security import password_digest
from src.services import machines as machine_service
from src.services.datasets import prepare
from src.schemas.machines import MachineInput, VersionInput


DEMO_MACHINE = "sorter-N23"


def seed():
    if len(settings.demo_password) < 12:
        raise RuntimeError("Set DEMO_PASSWORD before seeding.")
    rows, checksum = prepare(DatasetInput(name=SAMPLE_FILE, rows=sample_rows()))
    with pool.connection() as conn:
        for role in Role:
            if users.by_username(conn, role.value) is None:
                users.insert(conn, role.value, role.value, password_digest(settings.demo_password))
        dataset, _ = datasets.insert(conn, SAMPLE_FILE, checksum, rows, None)
    _seed_demo_machine(dataset["id"])
    with pool.connection() as conn:
        return conn.execute(
            "SELECT (SELECT count(*) FROM users) AS users, (SELECT count(*) FROM datasets) AS datasets,"
            " (SELECT count(*) FROM machines) AS machines"
        ).fetchone()


def _seed_demo_machine(dataset_id):
    """Install one codebook version so the machine starts occupied, idempotently."""
    with pool.connection() as conn:
        analyst = users.by_username(conn, Role.ANALYST.value)
        existing = conn.execute("SELECT id FROM machines WHERE name=%s", (DEMO_MACHINE,)).fetchone()
    actor_id = analyst["id"] if analyst else None
    if existing is not None:
        return
    machine = machine_service.create_machine(MachineInput(name=DEMO_MACHINE), actor_id)
    machine_service.publish(machine["id"], VersionInput(dataset_id=dataset_id), actor_id, "seed-demo-v1")


if __name__ == "__main__":
    pool.open(wait=True)
    try:
        print(json.dumps(seed()))
    finally:
        pool.close()
