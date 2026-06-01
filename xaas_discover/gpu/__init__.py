"""xaas_discover.gpu — GPU floating-point capability detection."""

from .detect import probe_gpu
from .profiles import GPU_FP_PROFILES, get_profile, get_recommendation

__all__ = [
    "probe_gpu",
    "GPU_FP_PROFILES",
    "get_profile",
    "get_recommendation",
]
