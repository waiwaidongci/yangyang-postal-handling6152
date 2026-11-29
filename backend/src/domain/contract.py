"""Input contract for 邮袋落箱冲击码本."""
from pydantic import BaseModel, ConfigDict, Field


SLUG = 'yangyang-postal-handling'
TITLE = '邮袋落箱冲击码本'
METHOD = 'BIRCH 聚类特征树'
TEAM = '栖汀校园邮务夜间分拨点'
WORKFLOW = '倾倒邮袋后记录包裹软着陆、擦碰和二次碰撞的衰减特征，夜班需要在小内存分拣机上形成稳定的码本。'
DOWNSTREAM = '向抽检台交接微簇中心、已有模式解释和待复查的弱支撑签名。'
RESOURCE = 'handling-signatures'
SAMPLE_FILE = 'mailbag-drop-N23.csv'
MIN_ROWS = 35


PRIMARY_OUTPUT = 'handling_microcluster'


class Observation(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, allow_inf_nan=False, strict=True)
    id: str = Field(min_length=1, max_length=48, pattern=r"^[A-Za-z0-9._-]+$")
    impact_g: float = Field(ge=0, le=45)
    ringdown_ms: float = Field(ge=0, le=900)
    rebound_pct: float = Field(ge=0, le=100)
    contact_ms: float = Field(ge=0, le=350)


class Parameters(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, strict=True)
    radius: float = Field(0.28, ge=0.14, le=0.65)


def normalize(rows):
    identifiers = {row["id"] for row in rows}
    if len(identifiers) != len(rows):
        raise ValueError("Observation IDs must be unique within a batch.")
    return rows
