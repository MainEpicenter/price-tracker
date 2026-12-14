from abc import ABC, abstractmethod
from typing import Any, Dict, Optional


class SiteAdapter(ABC):
    site_id: str = ""
    site_name: str = ""

    @abstractmethod
    def fetch_product(self, product_id: str, url: str, cached_html_path: Optional[str] = None) -> Dict[str, Any]:
        """Fetch and return normalized product snapshot dictionary."""
        raise NotImplementedError
