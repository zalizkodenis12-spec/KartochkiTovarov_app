"""
DWS Cards — Browser CDP Automation, Anti-Detect Humanizer, Seller Sandboxes & Marketplace Adapters.
Keeps Playwright-dependent exports optional so serverless deployments (Vercel) can still serve
sandbox pages and CDP status checks without bundling Playwright.
"""
from .cdp_manager import check_cdp_status, find_chrome_executable, launch_seller_chrome
from .sandbox_pages import get_sandbox_html

try:
    from .adapters import (
        BiglAdapter,
        HoroshopAdapter,
        OlxAdapter,
        PromAdapter,
        RozetkaAdapter,
        UniversalSmartMapper,
        ZakupkaAdapter,
        autofill_product_on_page,
        get_marketplace_adapter,
        inspect_dynamic_category_fields,
    )
    from .humanizer import human_pause, human_scroll_to, human_select_option, human_type
except ImportError:
    pass

__all__ = [
    "BiglAdapter",
    "HoroshopAdapter",
    "OlxAdapter",
    "PromAdapter",
    "RozetkaAdapter",
    "UniversalSmartMapper",
    "ZakupkaAdapter",
    "autofill_product_on_page",
    "check_cdp_status",
    "find_chrome_executable",
    "get_marketplace_adapter",
    "get_sandbox_html",
    "human_pause",
    "human_scroll_to",
    "human_select_option",
    "human_type",
    "inspect_dynamic_category_fields",
    "launch_seller_chrome",
]
