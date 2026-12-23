"""
Shared Pydantic Models & Data Contracts across all DWS Cards subsystems.
Every module (Ingestion, Media, AI, Automation, Exporters, Orchestrator, API)
speaks these exact data structures.
"""
from __future__ import annotations

from typing import Any, Literal
from pydantic import BaseModel, Field


MarketplaceType = Literal[
    "prom",
    "rozetka",
    "olx",
    "shafa",
    "horoshop",
    "bigl",
    "zakupka",
    "opencart",
    "universal",
]

ExecutionMode = Literal[
    "browser_cdp",
    "export_file",
    "hybrid_both",
]

BatchStatus = Literal[
    "draft",
    "running",
    "paused",
    "completed",
    "stopped",
    "failed",
]

ProductStatus = Literal[
    "queued",
    "scraping",
    "generating",
    "filling",
    "done",
    "review_needed",
    "error",
]


class FieldFillSettings(BaseModel):
    """
    Granular per-batch settings controlling EXACTLY what the combine fills,
    how it formats paragraphs, price markup, photo filtering, and AI behavior.
    """
    fill_title: bool = True
    fill_Title_ru: bool = False
    fill_description: bool = True
    fill_specs: bool = True
    fill_keywords: bool = True
    fill_price: bool = True
    fill_stock: bool = True
    fill_photos: bool = True
    fill_category: bool = True
    fill_sku: bool = True

    # Content & SEO controls
    language: Literal["uk", "uk_ru"] = "uk"
    description_style: Literal["clean_selling", "strict_rozetka", "compact_olx"] = "clean_selling"
    paragraphs_count: int = Field(default=3, ge=1, le=6)
    include_bullets: bool = True
    strip_stop_words: bool = True
    custom_stop_words: list[str] = Field(default_factory=list)
    custom_prompt_rules: str = ""

    # Price & Stock controls
    price_markup_percent: float = 0.0
    price_markup_fixed_uah: float = 0.0
    round_price_to_int: bool = True
    default_currency: str = "UAH"
    default_in_stock: bool = True
    availability_mode: Literal["in_stock", "out_of_stock", "on_order"] = "in_stock"
    preorder_days: int = Field(default=3, ge=1, le=90)
    sale_type: Literal["retail", "wholesale_only", "wholesale_and_retail", "service"] = "retail"
    price_from: bool = False

    # Photo pipeline controls
    max_photos: int = Field(default=4, ge=1, le=10)
    min_image_width: int = Field(default=500, ge=200, le=2000)
    min_image_height: int = Field(default=500, ge=200, le=2000)
    white_background_normalize: bool = True
    auto_search_photos_if_missing: bool = True
    research_source: Literal["auto", "rozetka", "prom", "web"] = "auto"
    check_duplicates: bool = True

    # Browser & Anti-detect controls
    save_mode: Literal["draft", "publish", "fill_only_no_submit"] = "draft"
    specs_mode: Literal["auto", "auto_vision", "manual"] = "auto_vision"
    vision_enabled: bool = True
    human_delay_min_sec: float = Field(default=1.2, ge=0.1, le=15.0)
    human_delay_max_sec: float = Field(default=3.2, ge=0.2, le=30.0)
    between_cards_delay_sec: float = Field(default=4.0, ge=0.2, le=60.0)
    enable_rescue_agent: bool = True
    target_admin_url: str = ""


class WholesaleTier(BaseModel):
    """Wholesale price tier (e.g. from 20 pcs -> 200 UAH)."""
    min_qty: int
    price: float


class ProductDimensions(BaseModel):
    """Physical dimensions (cm) and weight (kg) for marketplace logistics forms."""
    length_cm: float | None = None
    width_cm: float | None = None
    height_cm: float | None = None
    weight_kg: float | None = None


class RawProductInput(BaseModel):
    """Normalized raw product record coming out of ANY ingestion source."""
    raw_title: str
    sku: str = ""
    donor_url: str = ""
    raw_price: float | None = None
    currency: str = "UAH"
    raw_category: str = ""
    raw_description: str = ""
    brand: str = ""
    country: str = ""
    raw_specs: dict[str, str] = Field(default_factory=dict)
    raw_images: list[str] = Field(default_factory=list)
    in_stock: bool = True
    stock_quantity: int | None = None
    min_order_qty: int | None = None
    wholesale_prices: list[WholesaleTier] = Field(default_factory=list)
    product_type: str = "product"  # "product" | "service"
    availability_status: str = "in_stock"  # "in_stock" | "on_order" | "out_of_stock"
    dimensions: ProductDimensions | None = None
    mpn: str = ""
    gtin: str = ""
    packaging_type: str = ""
    folder_group: str = ""


class GeneratedCardData(BaseModel):
    """Structured marketplace-ready product card generated & sanitized for filling/export."""
    title_uk: str
    title_ru: str = ""
    description_uk: str = ""
    description_html_uk: str = ""
    description_ru: str = ""
    description_html_ru: str = ""
    bullets_uk: list[str] = Field(default_factory=list)
    brand: str = ""
    country: str = ""
    sku: str = ""
    category_hint: str = ""
    category_id: str = ""
    price: float | None = None
    currency: str = "UAH"
    in_stock: bool = True
    stock_quantity: int | None = None
    min_order_qty: int | None = None
    keywords_uk: list[str] = Field(default_factory=list)
    keywords_ru: list[str] = Field(default_factory=list)
    specs: dict[str, str] = Field(default_factory=dict)
    local_images: list[str] = Field(default_factory=list)
    remote_images: list[str] = Field(default_factory=list)
    condition: Literal["new", "used"] = "new"
    generation_source: str = "gemini"
    wholesale_prices: list[WholesaleTier] = Field(default_factory=list)
    product_type: str = "product"
    availability_status: str = "in_stock"
    dimensions: ProductDimensions = Field(default_factory=ProductDimensions)
    mpn: str = ""
    gtin: str = ""
    packaging_type: str = ""
    folder_group: str = ""
    location_region: str = ""
    sale_type: str = "retail"
    price_from: bool = False
    meta_title: str = ""
    meta_description: str = ""
    meta_keywords: str = ""
    instruction_text: str = ""
    related_query: str = ""


class CategoryFieldOption(BaseModel):
    """Represents a dynamic marketplace attribute discovered on the page ('Category Eyes')."""
    field_id: str = ""
    label: str
    selector: str = ""
    field_type: Literal["text", "number", "select", "combobox", "checkbox"] = "text"
    required: bool = False
    allowed_options: list[str] = Field(default_factory=list)


class AutofillResult(BaseModel):
    """Result returned by Playwright CDP Adapter or Remote Windows Runner for 1 product."""
    success: bool
    marketplace: str
    saved_as: str = "draft"
    product_url: str = ""
    filled_fields: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    validation_errors_fixed: list[str] = Field(default_factory=list)
    error: str = ""
    duration_sec: float = 0.0
