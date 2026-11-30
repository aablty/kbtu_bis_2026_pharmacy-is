# ERD — Pharmacy IS

Entity–relationship diagram of the PostgreSQL schema (generated from the SQLAlchemy models in `server/src/models`).
Only key attributes are listed; see the models for the full column set.

## Diagram

```mermaid
erDiagram
    CATEGORIES {
        int category_id PK
        string name
        string name_ru
        string slug UK
        int parent_id FK
    }
    SUPPLIERS {
        int supplier_id PK
        string name
        string contact_phone
        string address
    }
    MEDICINES {
        int medicine_id PK
        string name
        string manufacturer
        enum dosage_form
        date expiry_date
        decimal price
        bool requires_prescription
        int stock_quantity
        int reorder_threshold
        int version
        int category_id FK
        int supplier_id FK
        json image_urls
        string external_source_id UK
    }
    USERS {
        int user_id PK
        string email UK
        string password_hash
        string full_name
        enum role
        bool is_active
        string google_id UK
    }
    PRESCRIPTIONS {
        int prescription_id PK
        int customer_id FK
        int reviewed_by FK
        string file_url
        enum status
        string rejection_reason
    }
    ORDERS {
        int order_id PK
        int customer_id FK
        int prescription_id FK
        enum status
        enum fulfillment_type
        decimal total_amount
        string idempotency_key UK
    }
    ORDER_ITEMS {
        int order_item_id PK
        int order_id FK
        int medicine_id FK
        int quantity
        decimal unit_price
    }
    ORDER_STATUS_HISTORY {
        int history_id PK
        int order_id FK
        int changed_by FK
        enum status
    }
    PAYMENTS {
        int payment_id PK
        int order_id FK
        decimal amount
        enum method
        enum status
    }
    OTP_CODES {
        int otp_id PK
        int user_id FK
        int order_id FK
        enum purpose
        string destination
    }
    NOTIFICATIONS {
        int notification_id PK
        int user_id FK
        enum type
        string message
        int related_id
    }
    SALES {
        int sale_id PK
        int order_id FK
        int customer_id FK
        int employee_id FK
        decimal total_amount
    }
    SALE_ITEMS {
        int sale_item_id PK
        int sale_id FK
        int medicine_id FK
        int quantity
        decimal unit_price
    }

    %% Parent ||--o{ Child: one parent row, zero or many child rows (FK is mandatory on the child).
    CATEGORIES |o--o{ CATEGORIES : "parent of"
    CATEGORIES ||--o{ MEDICINES : "holds"
    SUPPLIERS ||--o{ MEDICINES : "supplies"
    MEDICINES ||--o{ ORDER_ITEMS : "ordered as"
    MEDICINES ||--o{ SALE_ITEMS : "sold as"
    USERS ||--o{ ORDERS : "places"
    USERS ||--o{ PRESCRIPTIONS : "uploads"
    USERS |o--o{ PRESCRIPTIONS : "reviews"
    USERS ||--o{ NOTIFICATIONS : "receives"
    USERS |o--o{ OTP_CODES : "issued to"
    USERS |o--o{ ORDER_STATUS_HISTORY : "changed by"
    USERS |o--o{ SALES : "customer of"
    USERS ||--o{ SALES : "rung up by"
    PRESCRIPTIONS |o--o{ ORDERS : "backs"
    ORDERS ||--o{ ORDER_ITEMS : "contains"
    ORDERS ||--o{ ORDER_STATUS_HISTORY : "has history"
    ORDERS ||--o{ PAYMENTS : "paid by"
    ORDERS |o--o{ OTP_CODES : "pickup code for"
    ORDERS |o--o| SALES : "converted to"
    SALES ||--o{ SALE_ITEMS : "contains"
```

## Legend

Read each relationship from the "one" side (the parent) to the "many" side (the child).

| Symbol | Meaning |
|---|---|
| `\|\|` | exactly one |
| `o\|` | zero or one |
| `o{` | zero or many |
| `\|\|--o{` | **1:M** — one parent row, zero or many child rows; the child's FK is mandatory |
| `\|o--o{` | **0..1:M** — the child's FK is nullable, so the child may have no parent |
| `\|o--o\|` | **0..1:0..1** — one-to-one at most, the FK is nullable on one side |
| `PK` | primary key |
| `FK` | foreign key |
| `UK` | unique key |

## Notes

- `CATEGORIES` is a self-referencing tree: `parent_id` is `NULL` for roots. Medicines point at leaf categories.
- `MEDICINES.dosage_form` is an enum; `MEDICINES.expiry_date` is nullable and only set for medicines that expire.
- `SALES.customer_id` is nullable: walk-in sales have no account. `SALES.employee_id` is mandatory.
- `ORDERS.order_id` in `SALES` is unique, so an order becomes at most one sale.
- `OTP_CODES` has exactly one owner in practice: `user_id` for email codes, `order_id` for pickup codes.
