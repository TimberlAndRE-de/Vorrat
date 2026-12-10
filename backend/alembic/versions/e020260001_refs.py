"""Pin directly related named reference lifetimes without changing row IDs."""
from alembic import op
import sqlalchemy as sa
import uuid

revision = 'e020260001_refs'
down_revision = 'e020260001'
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    if bind.dialect.name == 'sqlite' and not bind.connection.driver_connection.in_transaction:
        bind.exec_driver_sql('BEGIN IMMEDIATE')
    op.add_column('categories', sa.Column('category_uuid', sa.String(36)))
    for (identifier,) in bind.execute(sa.text('SELECT id FROM categories')):
        bind.execute(sa.text('UPDATE categories SET category_uuid=:uuid WHERE id=:id'),
                     {'uuid': str(uuid.uuid4()), 'id': identifier})
    op.create_index('ix_categories_category_uuid', 'categories', ['category_uuid'], unique=True)


def downgrade():
    raise RuntimeError('Use matched old image and verified pre-upgrade whole-data capture')
