"""``external_source`` / ``external_reference`` of a job, company or person, read from its links.

These used to be two columns. A record's Twenty link (or, for a job, a partner subrental
link) now lives in ``external_links``; this mixin keeps the two names readable so the API
and the code that only reads them are unchanged. It needs a loaded ``links`` relationship.
"""

from __future__ import annotations

# The systems whose link a record shows as its "external source", in priority order.
PRIMARY_SYSTEMS = ("twenty", "stockwire_subrental")


class PrimaryExternalLink:
    def _primary_link(self):
        links = [link for link in self.links if (link.instance_id or "") == "" and link.system in PRIMARY_SYSTEMS]
        links.sort(key=lambda link: PRIMARY_SYSTEMS.index(link.system))
        return links[0] if links else None

    @property
    def external_source(self) -> str | None:
        link = self._primary_link()
        return link.system if link else None

    @property
    def external_reference(self) -> str | None:
        link = self._primary_link()
        return link.external_id if link else None


class ProductExternalLink:
    """A product's ``external_source`` and "instance:id" ``external_reference``, from its links."""

    def _product_link(self):
        from app.domain.integrations.links import PRODUCT_SYSTEMS

        links = [link for link in self.links if link.system in PRODUCT_SYSTEMS]
        links.sort(key=lambda link: (PRODUCT_SYSTEMS.index(link.system), link.instance_id or ""))
        return links[0] if links else None

    @property
    def external_source(self) -> str | None:
        link = self._product_link()
        return link.system if link else None

    @property
    def external_reference(self) -> str | None:
        from app.domain.integrations.links import product_reference

        link = self._product_link()
        return product_reference(link.system, link.instance_id or "", link.external_id) if link else None
