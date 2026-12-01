"""Commercial editions — dataset paid; Academic Studio software is free/OSS.

Product 01: Global Faculty Intelligence (dataset) — priced separately.
Product 02: Academic Studio (software) — free under Apache 2.0; optional paid
Studio-ready GFI catalog activates into free Studio, it is not a software fee.
Encrypted catalog + device binding are Studio capabilities for purchased data packs.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class SKU(str, Enum):
    STANDARD_DATASET = "standard_dataset"
    ACADEMIC_STUDIO = "academic_studio"
    # Internal alias for Studio encrypted packaging (not sold separately).
    PROTECTED_DATASET = "protected_dataset"


@dataclass(frozen=True)
class ProductEdition:
    sku: SKU
    title: str
    list_price_usd: float
    sold_separately: bool
    includes_full_catalog: bool
    machine_readable_exports: bool  # unrestricted CSV/Excel/JSON/SQLite
    encrypted_catalog: bool
    device_bound: bool
    includes_studio_features: bool
    max_devices: int
    licence_included: bool
    licence_duration: str
    protection_summary: str


_EDITIONS: dict[SKU, ProductEdition] = {
    SKU.STANDARD_DATASET: ProductEdition(
        sku=SKU.STANDARD_DATASET,
        title="Global Faculty Intelligence",
        list_price_usd=14.99,
        sold_separately=True,
        includes_full_catalog=True,
        machine_readable_exports=True,
        encrypted_catalog=False,
        device_bound=False,
        includes_studio_features=False,
        max_devices=0,
        licence_included=True,
        licence_duration="perpetual",
        protection_summary=(
            "Individual perpetual licence included in purchase. Primary delivery is a "
            "private Google Sheets copy (viewer ACL + download/copy restrictions) with "
            "licence watermarking; optional fingerprinted Excel package remains available. "
            "Sheets ACL is access control, not absolute DRM. No separate activation fee. "
            "Dataset release is independent of Academic Studio AI/OAuth qualification."
        ),
    ),
    SKU.ACADEMIC_STUDIO: ProductEdition(
        sku=SKU.ACADEMIC_STUDIO,
        title="Academic Studio",
        list_price_usd=0.0,
        sold_separately=False,
        includes_full_catalog=False,
        machine_readable_exports=True,
        encrypted_catalog=True,
        device_bound=True,
        includes_studio_features=True,
        max_devices=2,
        licence_included=True,
        licence_duration="perpetual",
        protection_summary=(
            "Free open-source Academic Studio (Apache 2.0). Optional purchased Global "
            "Faculty Intelligence packs activate into Studio with device-bound delivery; "
            "that fee is for the data package, not for the software."
        ),
    ),
    # Kept so existing packages/tests that reference protected_dataset still resolve.
    # Not listed in customer-facing editions().
    SKU.PROTECTED_DATASET: ProductEdition(
        sku=SKU.PROTECTED_DATASET,
        title="Academic Studio (encrypted catalog packaging)",
        list_price_usd=0.0,
        sold_separately=False,
        includes_full_catalog=True,
        machine_readable_exports=False,
        encrypted_catalog=True,
        device_bound=True,
        includes_studio_features=True,
        max_devices=2,
        licence_included=True,
        licence_duration="perpetual",
        protection_summary="Internal packaging alias for encrypted GFI delivery — not a software SKU.",
    ),
}


def editions() -> dict[SKU, ProductEdition]:
    """Customer-facing editions: paid GFI plus free Academic Studio software."""
    return {
        k: v
        for k, v in _EDITIONS.items()
        if v.sold_separately or k == SKU.ACADEMIC_STUDIO
    }


def all_editions() -> dict[SKU, ProductEdition]:
    return dict(_EDITIONS)


def get_edition(sku: SKU | str) -> ProductEdition:
    if isinstance(sku, str):
        sku = SKU(sku)
    return _EDITIONS[sku]
