# Stock CSV Import/Export Format

Vorrat supports importing and exporting stock data as CSV, allowing bulk operations and integration with other tools.

## Endpoints

- `GET /api/stock/export.csv` — Export all current stock entries as CSV
- `POST /api/stock/import.csv` — Import stock entries from a CSV file

## CSV Format

### Headers

The CSV must have a header row with the following columns:

| Column | Type | Required | Description |
|--------|------|----------|-------------|
| `product_name` | string | Yes | Name of the product. If a product with this name already exists and no barcode is specified, the existing product is reused. |
| `barcode` | string | No | Product barcode. If present and a product with this barcode exists, the existing product is reused; otherwise a new product is created with this barcode. |
| `quantity_unit` | string | No | Unit the product is tracked in (e.g., "pcs", "kg"). Applied to a new product. A nonempty unit differing from a matched existing product rejects the row; amounts are never reinterpreted. |
| `location` | string | No | Location where the stock is stored (e.g., "Kitchen", "Pantry"). If a location with this name already exists, it is reused; otherwise a new location is created. |
| `amount` | float | Yes | Quantity of the item. Must be greater than 0. |
| `best_before_date` | date | No | Expiration/best-before date in ISO 8601 format (`YYYY-MM-DD`). |
| `expiry_kind` | string | No | `best_before`, `use_by`, `expiration` or `unknown`. Missing/blank legacy values default to `best_before`; unknown nonempty values reject the row. |
| `default_open_shelf_life_days` | integer | No | Product-level opened shelf life, 0–36500 days or blank. Applied to new products; a supplied column must match an existing product, so importing a batch cannot change other batches' expiry. |
| `does_not_spoil` | boolean | No | `true` or `false`. Applied to new products; nonempty values must match an existing product. Missing legacy values do not change existing products. |
| `purchased_date` | date | No | Date the stock entry was purchased, in ISO 8601 format (`YYYY-MM-DD`). |
| `opened_at` | date | No | Date the item was opened, in ISO 8601 format (`YYYY-MM-DD`). Combined with the product's open-shelf-life setting, this can bring the effective expiry earlier than `best_before_date` — losing this value on a round-trip could turn an already-expired opened item into one that no longer looks expired. |
| `price` | float | No | Per-unit price paid for the entry (in `quantity_unit`, not a total for the whole entry). Must not be negative. |
| `status` | string | No | **Export only** — derived field showing `ok`, `expiring_soon`, or `expired`. This column is ignored on import. |

All columns beyond `product_name`/`barcode`/`amount` are optional on import and read by name, not position — a CSV from before a column existed (or missing one entirely) still imports fine, with missing batch fields left null, expiry kind defaulting to `best_before`, and missing product defaults left unchanged on matched products. New products default to no opened shelf life and `does_not_spoil=false`.

### Legacy CSV example (still supported)

```csv
product_name,barcode,quantity_unit,location,amount,best_before_date,purchased_date,opened_at,price
Milk,3017620425035,l,Kitchen,1.0,2025-01-20,2025-01-10,2025-01-15,1.29
Bread,,pcs,Pantry,2.0,,,,
Cheese,5010477007856,kg,Kitchen,0.5,2025-02-15,2025-01-05,,4.50
```

## Import Behavior

- **Row-by-row processing**: Each row is processed independently. If a row contains an error, it is recorded in the error list but does not prevent subsequent rows from being imported.
- **Product matching**: If a barcode is provided, it takes precedence over the product name. Products are matched by barcode first, then by name (case-insensitive).
- **Location matching**: Locations are matched by name (case-insensitive). If a location doesn't exist, it is created.
- **Validation**: All rows are validated before being imported. The response includes the count of successfully imported rows and a list of any errors encountered.

### Response

The import endpoint returns a JSON response with the following structure:

```json
{
  "imported": 3,
  "errors": [
    {
      "row": 2,
      "error": "product_name is required"
    }
  ]
}
```

## Export Format

Export includes all stored date kinds and the product defaults needed for opened/nonspoil semantics, alongside quantities, units, prices and a derived `status`:

```csv
product_name,barcode,quantity_unit,location,amount,best_before_date,expiry_kind,default_open_shelf_life_days,does_not_spoil,purchased_date,opened_at,price,status
Milk,3017620425035,l,Kitchen,1.0,2032-02-29,use_by,3,false,2032-02-20,2032-02-25,1.29,ok
```

Status uses the earlier of the printed date and opened date plus product shelf life. Nonspoiling products always have status `ok`. `status` is ignored on import. Matching current products must have compatible units, opened shelf life and nonspoil semantics; conflicting rows are reported without changing those defaults.

Quantities must be positive finite decimal numbers at most 1e12, and prices finite numbers from 0 to 1e12. CSV uses a decimal point; the UI also accepts decimal commas. Dates use years 0001–9999 with valid leap-day semantics. Header names, rather than positions, control import. Bad rows are reported independently; database failures still roll back the entire import transaction.

CSV remains a partial inventory interchange format, **not a backup**. It does not preserve users, tokens, sessions, operation receipts, activity, pictures, notification acknowledgements or every product setting. Use the complete stopped `/data` volume for external recovery as documented in [external backups](external-backups.md).
