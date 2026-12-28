from collections.abc import Iterable

from app.scrapers.base import BaseStoreConnector
from app.scrapers.http import ScraperHttpClient


class ConnectorRegistry:
    def __init__(self, connector_classes: Iterable[type[BaseStoreConnector]] = ()) -> None:
        self._connectors: dict[str, type[BaseStoreConnector]] = {}
        for cls in connector_classes:
            self.register(cls)

    def register(self, connector_cls: type[BaseStoreConnector]) -> None:
        self._connectors[connector_cls.store_slug] = connector_cls

    def list_slugs(self) -> list[str]:
        return sorted(self._connectors.keys())

    def get(self, store_slug: str) -> type[BaseStoreConnector] | None:
        return self._connectors.get(store_slug)

    def create(
        self,
        store_slug: str,
        http_client: ScraperHttpClient | None = None,
    ) -> BaseStoreConnector:
        cls = self._connectors.get(store_slug)
        if cls is None:
            raise KeyError(f"Conector não registrado para a loja '{store_slug}'.")
        return cls(http_client=http_client)

    def resolve_slug_for_url(self, url: str) -> str | None:
        for slug, cls in self._connectors.items():
            instance = cls()
            if instance.can_handle_url(url):
                return slug
        return None


def build_default_registry() -> ConnectorRegistry:
    from app.scrapers.stores.amazon import AmazonBrazilConnector
    from app.scrapers.stores.boticario import BoticarioConnector
    from app.scrapers.stores.granado import GranadoConnector
    from app.scrapers.stores.inthebox import InTheBoxConnector
    from app.scrapers.stores.mercadolivre import MercadoLivreConnector
    from app.scrapers.stores.natura import NaturaConnector
    from app.scrapers.stores.nuancielo import NuancieloConnector

    return ConnectorRegistry(
        [
            MercadoLivreConnector,
            AmazonBrazilConnector,
            NaturaConnector,
            BoticarioConnector,
            GranadoConnector,
            NuancieloConnector,
            InTheBoxConnector,
        ]
    )
