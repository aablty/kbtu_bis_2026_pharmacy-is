"""add index on orders.status and medicines.category_id

Orders filtered by status (e.g. the pharmacist queue, the CSV export date-range
query filtered to a status) scan the whole table without this index.
medicines.category_id already got an index back in 42890a28a816
(ix_medicines_category_id) - this migration is a no-op for it via IF NOT
EXISTS, kept here so both indexes this task calls for are visible in one
place and the migration is safe to run against any environment's history.

Revision ID: a3d7c1b9e2f4
Revises: f7c3a9e2b6d4
Create Date: 2026-11-29 00:00:00.000000

"""

from typing import Sequence, Union

from alembic import op

revision: str = "a3d7c1b9e2f4"
down_revision: Union[str, Sequence[str], None] = "f7c3a9e2b6d4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("CREATE INDEX IF NOT EXISTS ix_orders_status ON orders (status)")
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_medicines_category_id ON medicines (category_id)"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_orders_status")
    # medicines.category_id's index predates this migration (42890a28a816) -
    # not dropped here, since this migration didn't create it.
