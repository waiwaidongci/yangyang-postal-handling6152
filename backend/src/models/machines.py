from uuid import uuid4

from psycopg.types.json import Jsonb


MACHINE = "id, name, current_version, created_at"
VERSION = ("id, machine_id, status, basis_version, gate_value, gate_eligible, radius, retained_codes, "
           "filled_codes, empty_codes, confirmed_empty_codes, failure, created_at, installed_at")
VERSION_FULL = VERSION + ", dataset_id, dataset_sha256, codebook, request_key"
SLOT = ("machine_id, code, state, center, center_version, occupancy, last_label_no, first_label_no, "
        "stop_last_label, stop_source, stopped_at")
LABEL = ("machine_id, code, occupancy, label_no, observation, center, decision, source, verified, "
         "recorded_at, verified_at")


def create_machine(conn, name, actor_id):
    machine_id = uuid4()
    created = conn.execute(
        f"INSERT INTO machines(id,name,created_by) VALUES (%s,%s,%s) "
        f"ON CONFLICT(name) DO NOTHING RETURNING {MACHINE}",
        (machine_id, name, actor_id),
    ).fetchone()
    if created:
        with conn.cursor() as cursor:
            cursor.executemany(
                "INSERT INTO machine_slots(machine_id,code,state,occupancy) VALUES (%s,%s,'empty',0)",
                [(machine_id, code) for code in range(1, 9)],
            )
        return created, True
    return conn.execute(f"SELECT {MACHINE} FROM machines WHERE name=%s", (name,)).fetchone(), False


def get_machine(conn, machine_id, lock=False):
    statement = f"SELECT {MACHINE} FROM machines WHERE id=%s"
    if lock:
        statement += " FOR UPDATE"
    return conn.execute(statement, (machine_id,)).fetchone()


def list_machines(conn, limit, offset):
    return conn.execute(
        f"SELECT {MACHINE} FROM machines ORDER BY created_at DESC, id DESC LIMIT %s OFFSET %s",
        (limit, offset),
    ).fetchall()


def slots(conn, machine_id):
    return conn.execute(
        f"SELECT {SLOT} FROM machine_slots WHERE machine_id=%s ORDER BY code", (machine_id,),
    ).fetchall()


def slot(conn, machine_id, code):
    return conn.execute(
        f"SELECT {SLOT} FROM machine_slots WHERE machine_id=%s AND code=%s", (machine_id, code),
    ).fetchone()


def version(conn, version_id):
    return conn.execute(f"SELECT {VERSION_FULL} FROM codebook_versions WHERE id=%s", (version_id,)).fetchone()


def versions(conn, machine_id, limit, offset):
    return conn.execute(
        f"SELECT {VERSION} FROM codebook_versions WHERE machine_id=%s "
        f"ORDER BY created_at DESC, id DESC LIMIT %s OFFSET %s", (machine_id, limit, offset),
    ).fetchall()


def installed_version(conn, machine_id):
    return conn.execute(
        f"SELECT {VERSION_FULL} FROM codebook_versions WHERE machine_id=%s AND status='installed'",
        (machine_id,),
    ).fetchone()


def version_by_key(conn, machine_id, key):
    return conn.execute(
        f"SELECT {VERSION_FULL} FROM codebook_versions WHERE machine_id=%s AND request_key=%s",
        (machine_id, key),
    ).fetchone()


def insert_version(conn, machine_id, key, candidate, dataset, actor_id, installed):
    status = "installed" if installed else "rejected"
    return conn.execute(
        f"""INSERT INTO codebook_versions(id,machine_id,request_key,status,basis_version,gate_value,
            gate_eligible,radius,dataset_id,dataset_sha256,codebook,retained_codes,filled_codes,
            empty_codes,confirmed_empty_codes,failure,created_by,installed_at)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,
                CASE WHEN %s THEN now() ELSE NULL END)
        RETURNING {VERSION}""",
        (uuid4(), machine_id, key, status, candidate.basis_version, candidate.gate_value,
         candidate.gate_eligible, candidate.radius, dataset["id"], dataset["checksum"],
         Jsonb(candidate.codebook), Jsonb(candidate.retained), Jsonb(candidate.filled),
         Jsonb(candidate.empty), Jsonb(candidate.confirmed_empty), candidate.failure,
         actor_id, installed),
    ).fetchone()


def retire_installed(conn, machine_id):
    conn.execute(
        "UPDATE codebook_versions SET status='superseded' WHERE machine_id=%s AND status='installed'",
        (machine_id,),
    )


def pin_filled(conn, machine_id, version_id, codebook, filled):
    """Pin centers on freshly filled codes only; retained codes keep their state."""
    filled = set(filled)
    for entry in codebook:
        if entry["code"] not in filled:
            continue
        conn.execute(
            """UPDATE machine_slots SET state='occupied', center=%s, center_version=%s,
               occupancy=occupancy+1, first_label_no=last_label_no+1,
               stop_last_label=NULL, stop_source=NULL, stopped_at=NULL
            WHERE machine_id=%s AND code=%s AND state='empty'""",
            (Jsonb(entry["center"]), version_id, machine_id, entry["code"]),
        )
    conn.execute("UPDATE machines SET current_version=%s WHERE id=%s", (version_id, machine_id))


def record_label(conn, machine_id, code, occupancy, label_no, observation, center, decision, source, actor_id):
    row = conn.execute(
        f"""INSERT INTO box_labels(machine_id,code,occupancy,label_no,observation,center,decision,source,recorded_by)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING {LABEL}""",
        (machine_id, code, occupancy, label_no, Jsonb(observation), Jsonb(center), decision,
         source.value, actor_id),
    ).fetchone()
    conn.execute(
        "UPDATE machine_slots SET last_label_no=%s WHERE machine_id=%s AND code=%s",
        (label_no, machine_id, code),
    )
    return row


def label(conn, machine_id, code, label_no):
    return conn.execute(
        f"SELECT {LABEL} FROM box_labels WHERE machine_id=%s AND code=%s AND label_no=%s",
        (machine_id, code, label_no),
    ).fetchone()


def labels(conn, machine_id):
    return conn.execute(
        f"SELECT {LABEL} FROM box_labels WHERE machine_id=%s ORDER BY code, occupancy, label_no",
        (machine_id,),
    ).fetchall()


def labels_for(conn, machine_id, code):
    return conn.execute(
        f"SELECT {LABEL} FROM box_labels WHERE machine_id=%s AND code=%s ORDER BY occupancy, label_no",
        (machine_id, code),
    ).fetchall()


def occupancy_labels(conn, machine_id, code, occupancy):
    return conn.execute(
        """SELECT label_no, verified FROM box_labels
        WHERE machine_id=%s AND code=%s AND occupancy=%s ORDER BY label_no""",
        (machine_id, code, occupancy),
    ).fetchall()


def verify_label(conn, machine_id, code, occupancy, label_no, actor_id):
    return conn.execute(
        """UPDATE box_labels SET verified=true, verified_by=%s, verified_at=now()
        WHERE machine_id=%s AND code=%s AND occupancy=%s AND label_no=%s AND NOT verified
        RETURNING label_no""",
        (actor_id, machine_id, code, occupancy, label_no),
    ).fetchone()


def get_stop(conn, machine_id, code, occupancy):
    return conn.execute(
        "SELECT last_label, source, reported_at FROM stop_reports WHERE machine_id=%s AND code=%s AND occupancy=%s",
        (machine_id, code, occupancy),
    ).fetchone()


def set_stop(conn, machine_id, code, occupancy, last_label, source, actor_id):
    return conn.execute(
        """INSERT INTO stop_reports(machine_id,code,occupancy,last_label,source,reported_by)
        VALUES (%s,%s,%s,%s,%s,%s)
        ON CONFLICT(machine_id,code,occupancy) DO UPDATE
        SET last_label=EXCLUDED.last_label, source=EXCLUDED.source, reported_by=EXCLUDED.reported_by,
            reported_at=now()
        RETURNING last_label, source, reported_at""",
        (machine_id, code, occupancy, last_label, source.value, actor_id),
    ).fetchone()


def release_slot(conn, machine_id, code):
    conn.execute(
        """UPDATE machine_slots SET state='empty', center=NULL, center_version=NULL,
           first_label_no=NULL, stop_last_label=NULL, stop_source=NULL, stopped_at=NULL
        WHERE machine_id=%s AND code=%s""", (machine_id, code),
    )


def record_release(conn, machine_id, code, occupancy, through, actor_id):
    return conn.execute(
        """INSERT INTO code_releases(machine_id,code,occupancy,through,released_by)
        VALUES (%s,%s,%s,%s,%s)
        ON CONFLICT(machine_id,code,occupancy) DO NOTHING
        RETURNING released_at""",
        (machine_id, code, occupancy, through, actor_id),
    ).fetchone()


def latest_release(conn, machine_id, code, occupancy):
    return conn.execute(
        "SELECT released_at, through FROM code_releases WHERE machine_id=%s AND code=%s AND occupancy=%s",
        (machine_id, code, occupancy),
    ).fetchone()
