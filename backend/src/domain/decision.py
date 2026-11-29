"""Handoff criterion for 邮袋落箱冲击码本."""


RULE = {"metric": 'frequent_signature_share', "operator": '>=', "threshold": 0.78,
        "success_action": 'install_handling_codebook', "fallback_action": 'retain_signature_samples'}


def handoff(result):
    value = result["metrics"][RULE["metric"]]
    eligible = value >= RULE["threshold"]
    return {
        **RULE, "observed": value, "eligible": eligible,
        "action": RULE["success_action"] if eligible else RULE["fallback_action"],
        "review_ids": [row["id"] for row in result["records"] if row["review"]],
    }
