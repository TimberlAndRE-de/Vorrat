from datetime import date, datetime
from typing import Literal, ClassVar

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.utils import normalize_barcode


def _strip_name(v: str | None) -> str | None:
    return v.strip() if isinstance(v, str) else v


class NamedWrite(BaseModel):
    """Create/update body for a table whose only writable field is its name
    (Location, Category) -- the four per-entity variants were byte-identical."""

    name: str = Field(min_length=1)

    _strip_name = field_validator("name", mode="before")(_strip_name)


class NamedRead(BaseModel):
    """Read model matching NamedWrite's tables."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    created_at: datetime


class LocationRead(NamedRead):
    location_uuid: str


class CategoryRead(NamedRead):
    category_uuid: str


class ProductCreate(BaseModel):
    barcode: str | None = None
    name: str = Field(min_length=1)
    image_url: str | None = None
    category_id: int | None = None
    quantity_unit: str = "pcs"
    default_location_id: int | None = None
    default_best_before_days: int | None = Field(default=None,ge=0,le=36500)
    default_open_shelf_life_days: int | None = Field(default=None,ge=0,le=36500)
    low_stock_threshold: float | None = Field(default=None, gt=0, le=1e12, allow_inf_nan=False)
    target_stock_level: float | None = Field(default=None, gt=0, le=1e12, allow_inf_nan=False)
    default_consume_amount: float | None = Field(default=None, gt=0, le=1e12, allow_inf_nan=False)
    does_not_spoil: bool = False
    expiring_soon_days: int | None = Field(default=None, gt=0,le=36500)

    _strip_name = field_validator("name", mode="before")(_strip_name)
    _normalize_barcode = field_validator("barcode", mode="before")(normalize_barcode)


class NonNullPatch(BaseModel):
    nonnullable_fields: ClassVar[frozenset[str]] = frozenset()

    @model_validator(mode='before')
    @classmethod
    def reject_explicit_null(cls, value):
        if isinstance(value,dict) and any(key in value and value[key] is None for key in cls.nonnullable_fields):
            raise ValueError('null is not allowed for required fields; omit unchanged fields')
        return value


class ProductUpdate(NonNullPatch):
    nonnullable_fields = frozenset({'name','quantity_unit','does_not_spoil'})
    barcode: str | None = None
    name: str | None = Field(default=None, min_length=1)
    image_url: str | None = None
    category_id: int | None = None
    quantity_unit: str | None = None
    default_location_id: int | None = None
    default_best_before_days: int | None = Field(default=None,ge=0,le=36500)
    default_open_shelf_life_days: int | None = Field(default=None,ge=0,le=36500)
    low_stock_threshold: float | None = Field(default=None, gt=0, le=1e12, allow_inf_nan=False)
    target_stock_level: float | None = Field(default=None, gt=0, le=1e12, allow_inf_nan=False)
    default_consume_amount: float | None = Field(default=None, gt=0, le=1e12, allow_inf_nan=False)
    does_not_spoil: bool | None = None
    expiring_soon_days: int | None = Field(default=None, gt=0,le=36500)

    _strip_name = field_validator("name", mode="before")(_strip_name)
    _normalize_barcode = field_validator("barcode", mode="before")(normalize_barcode)


class ProductRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    product_uuid: str
    revision: int
    barcode: str | None
    extra_barcodes: list[str]
    name: str
    image_url: str | None
    category_id: int | None
    category_name: str | None
    category_uuid: str | None
    quantity_unit: str
    default_location_id: int | None
    default_location_uuid: str | None
    default_best_before_days: int | None
    default_open_shelf_life_days: int | None
    low_stock_threshold: float | None
    target_stock_level: float | None
    default_consume_amount: float | None
    does_not_spoil: bool
    expiring_soon_days: int | None
    created_at: datetime


class ProductMerge(BaseModel):
    """Body for POST /api/products/{id}/merge -- the product being kept."""

    into_product_id: int
    into_product_uuid: str
    into_revision: int


class ProductBarcodeCreate(BaseModel):
    code: str = Field(min_length=1)

    _normalize_barcode = field_validator("code", mode="before")(normalize_barcode)


class StockEntryCreate(BaseModel):
    product_uuid: str
    product_revision: int
    product_id: int
    location_id: int | None = None
    amount: float = Field(gt=0, le=1e12, allow_inf_nan=False)
    best_before_date: date | None = None
    expiry_kind: Literal['best_before','use_by','expiration','unknown'] = 'best_before'
    purchased_date: date | None = None
    # Per-unit price -- see StockEntry.price's docstring in models.py for
    # why per-unit rather than a total for the whole entry.
    price: float | None = Field(default=None, ge=0, le=1e12, allow_inf_nan=False)


class StockEntryUpdate(NonNullPatch):
    nonnullable_fields = frozenset(['amount', 'expiry_kind'])
    location_id: int | None = None
    amount: float | None = Field(default=None, gt=0, le=1e12, allow_inf_nan=False)
    best_before_date: date | None = None
    expiry_kind: Literal['best_before','use_by','expiration','unknown'] | None = None
    purchased_date: date | None = None
    opened_at: date | None = None
    price: float | None = Field(default=None, ge=0, le=1e12, allow_inf_nan=False)


class StockEntryConsume(BaseModel):
    amount: float = Field(gt=0, le=1e12, allow_inf_nan=False)
    reason: Literal["used", "spoiled"] = "used"


class StockEntryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    batch_uuid: str
    revision: int
    product_uuid: str
    product_id: int
    location_id: int | None
    location_uuid: str | None
    amount: float
    best_before_date: date | None
    expiry_kind: str
    purchased_date: date | None
    opened_at: date | None
    price: float | None
    created_at: datetime
    updated_at: datetime


class StockConsumeResult(BaseModel):
    """consume_stock's response: the surviving entry (or null if it was fully
    consumed and deleted) plus the id of the ConsumptionLog row that was
    written, which the frontend needs to later call /stock/undo/{log_id}
    (#160) if the user hits Undo."""

    entry: StockEntryRead | None
    consumption_log_id: int
    operation_uuid: str


class StockOverviewItem(StockEntryRead):
    product_image_url: str | None = None
    product_open_shelf_life_days: int | None = None
    product_does_not_spoil: bool = False
    product_name: str
    product_barcode: str | None
    product_category: str | None
    product_low_stock_threshold: float | None
    product_quantity_unit: str
    location_name: str | None
    # Canonical expiry used for status/filtering/sorting (#225): the earlier
    # of best_before_date and opened_at + the product's open shelf life, or
    # just best_before_date if the item was never opened/has no BBD. Exposed
    # so the frontend can bucket/display the same date the backend's own
    # status and expiring_within_days filter are based on, rather than
    # re-deriving it (or, before this, only ever looking at best_before_date).
    effective_expiry_date: date | None
    status: str


class BulkStockEntryIds(BaseModel):
    entry_ids: list[int] = Field(min_length=1)
    targets: dict[str,list[str | int]]


class BulkStockConsume(BulkStockEntryIds):
    reason: Literal["used", "spoiled"] = "used"


class BulkStockMove(BulkStockEntryIds):
    location_id: int


class BulkStockConsumeResult(BaseModel):
    consumed: int


class BulkStockDeleteResult(BaseModel):
    deleted: int


class BulkStockMoveResult(BaseModel):
    moved: int
    entries: list[StockEntryRead]


class StockImportRowError(BaseModel):
    row: int
    error: str


class StockImportResult(BaseModel):
    imported: int
    errors: list[StockImportRowError]


class ConsumptionLogRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    product_id: int
    product_uuid: str | None = None
    operation_uuid: str
    amount: float
    reason: str
    quantity_unit: str | None = None
    # Snapshotted per-unit price from the source StockEntry at
    # consume/spoil time -- see ConsumptionLog.price's docstring.
    price: float | None = None
    created_at: datetime


class ConsumptionLogItem(ConsumptionLogRead):
    product_name: str


class AppSettingsRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    expiring_soon_days: int
    currency: str
    notifications_enabled: bool


class AppSettingsUpdate(NonNullPatch):
    nonnullable_fields = frozenset(['currency', 'expiring_soon_days', 'notifications_enabled'])
    """Every field optional so this is a real PATCH: with a second setting
    added (#324), a required field would mean any partial update silently
    reset the other one."""

    expiring_soon_days: int | None = Field(default=None, gt=0,le=36500)
    notifications_enabled: bool | None = None
    currency: str | None = Field(default=None, min_length=3, max_length=3)

    @field_validator("currency", mode="before")
    @classmethod
    def _upper_currency(cls, v):
        return v.strip().upper() if isinstance(v, str) else v


class StatsAttentionItem(BaseModel):
    """One expired/expiring-soon batch, in the flattest shape a Home
    Assistant `rest` sensor can template over (#327) -- a sensor's state is
    capped at 255 chars, so the names have to arrive as JSON attributes."""

    product: str
    amount: float
    unit: str
    expiry: date
    status: str


class StatsRead(BaseModel):
    total_products: int
    total_stock_entries: int
    expired: int
    expiring_soon: int
    low_stock_products: int
    earliest_expiry: date | None
    # Sum of amount * price across current stock entries that have a price
    # set -- entries with no price are simply skipped (not treated as
    # free), so this is a lower bound whenever some entries are unpriced.
    # 0 (not null) when nothing is priced, matching the other counters here.
    total_value: float
    # The batches behind the `expired`/`expiring_soon` counters, soonest
    # first, capped at _MAX_ATTENTION_ITEMS -- so an HA notification can name
    # what's going off instead of only counting it.
    attention: list[StatsAttentionItem]


class ShoppingListItemCreate(BaseModel):
    product_uuid: str | None = None
    product_revision: int | None = None
    product_id: int | None = None
    name: str | None = Field(default=None, min_length=1)
    amount: float = Field(default=1, gt=0, le=1e12, allow_inf_nan=False)
    unit: str | None = None
    category_id: int | None = None

    _strip_name = field_validator("name", mode="before")(_strip_name)

    @model_validator(mode="after")
    def _require_product_or_name(self) -> "ShoppingListItemCreate":
        if self.product_id is None and not self.name:
            raise ValueError("Either product_id or name is required")
        return self

    @model_validator(mode="after")
    def _category_only_for_free_text(self) -> "ShoppingListItemCreate":
        if self.category_id is not None and self.product_id is not None:
            raise ValueError("category_id can only be set on a free-text item (product_id must be null)")
        return self


class ShoppingListItemUpdate(NonNullPatch):
    nonnullable_fields = frozenset(['amount', 'done'])
    product_uuid: str | None = None
    product_revision: int | None = None
    product_id: int | None = None
    name: str | None = Field(default=None, min_length=1)
    amount: float | None = Field(default=None, gt=0, le=1e12, allow_inf_nan=False)
    unit: str | None = None
    done: bool | None = None
    category_id: int | None = None

    _strip_name = field_validator("name", mode="before")(_strip_name)


class ShoppingListItemRead(BaseModel):
    product_uuid: str | None
    product_revision: int | None
    model_config = ConfigDict(from_attributes=True)

    id: int
    item_uuid: str
    revision: int
    product_id: int | None
    name: str
    amount: float
    unit: str | None
    done: bool
    category_id: int | None
    category_name: str | None
    category_uuid: str | None
    created_at: datetime
