"""Deterministic simulated observations for the documented workflow."""
import numpy as np


def observation(i, rng):
    centers = ((4, 139, 7, 73), (11, 201, 18, 54), (20, 315, 41, 24), (27, 439, 50, 18))
    impact, decay, rebound, contact = np.array(centers[i % 4]) + rng.normal(0, [0.42, 11, 0.92, 2.6])
    if i % 41 == 0:
        decay += i + 46
        rebound += 15
    return {"impact_g": impact, "ringdown_ms": decay, "rebound_pct": rebound, "contact_ms": contact}


def sample_rows():
    rng = np.random.default_rng(567)
    rows = []
    for i in range(180):
        observation_data = observation(i, rng)
        values = {key: value.item() if isinstance(value, np.generic) else value
                  for key, value in observation_data.items()}
        rows.append({"id": f"postal-han-{i + 1:03d}", **values})
    return rows
