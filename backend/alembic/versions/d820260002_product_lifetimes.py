"""Support already-migrated review builds without guessing legacy ownership."""
from alembic import op
import sqlalchemy as sa
import uuid

revision = 'd820260002'
down_revision = 'd820260001'
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    if bind.dialect.name == 'sqlite' and not bind.connection.driver_connection.in_transaction:
        bind.exec_driver_sql('BEGIN IMMEDIATE')
    if 'product_uuid' not in {c['name'] for c in sa.inspect(bind).get_columns('products')}:
        op.add_column('products', sa.Column('product_uuid', sa.String(36)))
        for (identifier,) in bind.execute(sa.text('SELECT id FROM products')):
            bind.execute(sa.text('UPDATE products SET product_uuid=:uuid WHERE id=:id'), {'uuid':str(uuid.uuid4()), 'id':identifier})
        op.create_index('ix_products_product_uuid', 'products', ['product_uuid'], unique=True)
    if 'product_uuid' not in {c['name'] for c in sa.inspect(bind).get_columns('legacy_product_images')}:
        # A previous build may already have recycled a numeric product ID.
        # Preserve these originals as unbound evidence; never infer a UUID.
        op.add_column('legacy_product_images', sa.Column('product_uuid', sa.String(36)))
        op.create_index('ix_legacy_product_images_product_uuid', 'legacy_product_images', ['product_uuid'])


def downgrade():
    raise RuntimeError('Restore matching whole-volume pre-upgrade capture')
