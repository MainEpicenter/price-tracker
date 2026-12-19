from .ably import AblyAdapter
from .base import SiteAdapter
from .musinsa import MusinsaAdapter
from .oliveyoung import OliveYoungAdapter
from .zigzag import ZigzagAdapter

ADAPTERS = {
    "musinsa": MusinsaAdapter(),
    "oliveyoung": OliveYoungAdapter(),
    "zigzag": ZigzagAdapter(),
    "ably": AblyAdapter(),
}


def get_adapter(site: str) -> SiteAdapter:
    if site not in ADAPTERS:
        raise ValueError(f"Unsupported site: {site}")
    return ADAPTERS[site]
