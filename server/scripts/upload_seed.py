"""One-off: load the public demo dataset in seed/ into the database.

    uv run python -m scripts.upload_seed

Reads seed/suppliers.csv, seed/categories.csv, seed/medicines.csv and
seed/users.csv (repo root) and upserts them by their natural key (supplier
name, category slug, medicine external_source_id, user email), in that
order since medicines reference categories/suppliers. Safe to re-run.
"""

import csv
from pathlib import Path

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from src.core.config import get_settings
from src.core.security import hash_password
from src.models.category import Category
from src.models.enums import DosageForm, UserRole
from src.models.medicine import Medicine
from src.models.supplier import Supplier
from src.models.user import User

SEED_DIR = Path(__file__).resolve().parents[2] / "seed"


def _rows(filename: str) -> list[dict[str, str]]:
    with (SEED_DIR / filename).open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def _bool(value: str) -> bool:
    return value.strip().lower() in {"true", "1", "yes"}


def load_suppliers(session: Session) -> dict[str, int]:
    by_name: dict[str, int] = {}
    for row in _rows("suppliers.csv"):
        supplier = session.scalar(select(Supplier).where(Supplier.name == row["name"]))
        if supplier is None:
            supplier = Supplier(name=row["name"])
            session.add(supplier)
        supplier.contact_phone = row["contact_phone"] or None
        supplier.address = row["address"] or None
        session.flush()
        by_name[row["name"]] = supplier.supplier_id
    return by_name


def load_categories(session: Session) -> dict[str, int]:
    by_slug: dict[str, int] = {}
    rows = _rows("categories.csv")
    # Parents must exist before children resolve parent_slug - this file lists
    # parents first, but sort defensively so load order never matters.
    rows.sort(key=lambda r: bool(r["parent_slug"].strip()))
    for row in rows:
        category = session.scalar(select(Category).where(Category.slug == row["slug"]))
        if category is None:
            category = Category(slug=row["slug"])
            session.add(category)
        category.name = row["name"]
        category.name_ru = row["name_ru"] or None
        parent_slug = row["parent_slug"].strip()
        category.parent_id = by_slug.get(parent_slug) if parent_slug else None
        session.flush()
        by_slug[row["slug"]] = category.category_id
    return by_slug


def load_medicines(
    session: Session, categories: dict[str, int], suppliers: dict[str, int]
) -> None:
    for row in _rows("medicines.csv"):
        medicine = session.scalar(
            select(Medicine).where(
                Medicine.external_source_id == row["external_source_id"]
            )
        )
        if medicine is None:
            medicine = Medicine(external_source_id=row["external_source_id"])
            session.add(medicine)
        medicine.name = row["name"]
        medicine.manufacturer = row["manufacturer"] or None
        medicine.dosage_form = (
            DosageForm(row["dosage_form"]) if row["dosage_form"] else None
        )
        medicine.price = row["price"]
        medicine.requires_prescription = _bool(row["requires_prescription"])
        medicine.stock_quantity = int(row["stock_quantity"])
        medicine.reorder_threshold = int(row["reorder_threshold"])
        medicine.category_id = categories[row["category_slug"]]
        medicine.supplier_id = suppliers[row["supplier_name"]]
        medicine.image_urls = [row["image_url"]] if row["image_url"] else []


def load_users(session: Session) -> None:
    for row in _rows("users.csv"):
        user = session.scalar(select(User).where(User.email == row["email"]))
        if user is None:
            user = User(email=row["email"], role=UserRole(row["role"]))
            session.add(user)
        user.full_name = row["full_name"] or None
        user.role = UserRole(row["role"])
        user.password_hash = hash_password(row["password"])
        user.phone = row["phone"] or None
        user.notify_email = _bool(row["notify_email"])
        user.notify_whatsapp = _bool(row["notify_whatsapp"])
        user.is_active = True


def main() -> None:
    engine = create_engine(get_settings().database_url)
    with Session(engine) as session, session.begin():
        suppliers = load_suppliers(session)
        categories = load_categories(session)
        load_medicines(session, categories, suppliers)
        load_users(session)
    print(
        f"seeded {len(suppliers)} suppliers, {len(categories)} categories, "
        f"{len(_rows('medicines.csv'))} medicines, {len(_rows('users.csv'))} users"
    )


if __name__ == "__main__":
    main()
