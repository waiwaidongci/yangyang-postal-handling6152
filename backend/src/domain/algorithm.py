"""Build a compact BIRCH codebook for parcel handling sensor signatures."""
import numpy as np
from sklearn.cluster import Birch
from sklearn.metrics import pairwise_distances_argmin_min

from src.domain.numeric import matrix, number


CHANNELS = ("impact_g", "ringdown_ms", "rebound_pct", "contact_ms")
SCALES = np.array([12, 260, 28, 90])
BLOCK_SIZE = 30
SUPPORT_FLOOR = 4


def fit_codebook(data, radius):
    tree = Birch(threshold=radius, branching_factor=16, n_clusters=None, compute_labels=False)
    for start in range(0, len(data), BLOCK_SIZE):
        tree.partial_fit(data[start:start + BLOCK_SIZE])
    return tree.subcluster_centers_


def evaluate(rows, params):
    measured = matrix(rows, CHANNELS)
    normalized = measured / SCALES
    if len(np.unique(normalized, axis=0)) < 3:
        raise ValueError("At least three distinct handling signatures are needed to build a codebook.")
    centers = fit_codebook(normalized, params.radius)
    membership, distances = pairwise_distances_argmin_min(normalized, centers)
    counts = np.bincount(membership, minlength=len(centers))
    populated = np.flatnonzero(counts)
    order = sorted(populated, key=lambda i: (-counts[i], *centers[i]))
    ranks = {index: rank for rank, index in enumerate(order, 1)}
    assigned_support = counts[membership]
    scarce_or_remote = (assigned_support < SUPPORT_FLOOR) | (distances > params.radius * 1.5)
    if len(order) < 2:
        raise ValueError("Only one handling signature emerged. Choose a smaller microcluster radius.")
    return {
        "metrics": {
            "frequent_signature_share": number(np.mean(~scarce_or_remote)),
            "microcluster_count": len(order),
            "record_reduction_ratio": number(len(populated) / len(rows)),
        },
        "diagnostics": {
            "sensor_units_per_codebook_scale": dict(zip(CHANNELS, SCALES.tolist())),
            "count_floor": SUPPORT_FLOOR,
            "chunk_size": BLOCK_SIZE,
            "microclusters": [
                {"code": ranks[index], "samples": int(counts[index]),
                 "center_sensor_units": dict(zip(CHANNELS, map(number, centers[index] * SCALES)))}
                for index in order
            ],
        },
        "records": [
            {"id": row["id"], "handling_microcluster": ranks[index], "code_distance": number(distance),
             "signature_support": int(support), "review": bool(flag)}
            for row, index, distance, support, flag in zip(rows, membership, distances, assigned_support, scarce_or_remote)
        ],
    }
