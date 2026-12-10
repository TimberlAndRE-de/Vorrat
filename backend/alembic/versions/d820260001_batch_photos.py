"""Independent batch photos and conservatively preserved legacy media."""
from alembic import op
import sqlalchemy as sa
import uuid
from urllib.parse import urlsplit

revision = 'd820260001'
down_revision = 'd620260001'
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    if bind.dialect.name == 'sqlite' and not bind.connection.driver_connection.in_transaction:
        bind.exec_driver_sql('BEGIN IMMEDIATE')
    op.add_column('products', sa.Column('product_uuid', sa.String(36)))
    for (identifier,) in bind.execute(sa.text('SELECT id FROM products')):
        bind.execute(sa.text('UPDATE products SET product_uuid=:uuid WHERE id=:id'), {'uuid':str(uuid.uuid4()), 'id':identifier})
    op.create_index('ix_products_product_uuid', 'products', ['product_uuid'], unique=True)
    op.add_column('stock_entries', sa.Column('batch_uuid', sa.String(36)))
    for (identifier,) in bind.execute(sa.text('SELECT id FROM stock_entries')):
        bind.execute(sa.text('UPDATE stock_entries SET batch_uuid=:uuid WHERE id=:id'), {'uuid':str(uuid.uuid4()), 'id':identifier})
    op.create_index('ix_stock_entries_batch_uuid', 'stock_entries', ['batch_uuid'], unique=True)
    op.create_table('batch_photos',
        sa.Column('id', sa.String(32), primary_key=True),
        sa.Column('stock_id', sa.Integer(), sa.ForeignKey('stock_entries.id')),
        sa.Column('consumption_log_id', sa.Integer(), sa.ForeignKey('consumption_log.id')),
        sa.Column('product_name', sa.String(), nullable=False),
        sa.Column('caption', sa.String(200), nullable=False),
        sa.Column('purpose', sa.String(16), nullable=False),
        sa.Column('size', sa.Integer(), nullable=False), sa.Column('sha256', sa.String(64), nullable=False),
        sa.Column('width', sa.Integer(), nullable=False), sa.Column('height', sa.Integer(), nullable=False),
        sa.Column('created_at', sa.DateTime(), server_default=sa.func.now(), nullable=False))
    op.create_index('ix_batch_photos_stock_id', 'batch_photos', ['stock_id'])
    op.create_index('ix_batch_photos_consumption_log_id', 'batch_photos', ['consumption_log_id'])
    legacy = op.create_table('legacy_product_images',
        sa.Column('id', sa.String(64), primary_key=True),
        sa.Column('product_id', sa.Integer(), nullable=False),
        sa.Column('product_uuid', sa.String(36)),
        sa.Column('product_name', sa.String(), nullable=False),
        sa.Column('reference', sa.String(), nullable=False))
    op.create_index('ix_legacy_product_images_product_id', 'legacy_product_images', ['product_id'])
    op.create_index('ix_legacy_product_images_product_uuid', 'legacy_product_images', ['product_uuid'])
    for row in bind.execute(sa.text('SELECT id,name,image_url,product_uuid FROM products WHERE image_url IS NOT NULL')).mappings():
        try:
            url = urlsplit(row['image_url'])
            off = url.scheme == 'https' and url.hostname == 'images.openfoodfacts.org' and not url.username and not url.password and url.port in (None, 443)
        except ValueError:
            off = False
        # Local caches have no reliable source provenance in the old schema.
        if off:
            continue
        bind.execute(legacy.insert().values(id='legacy-'+str(row['id']), product_id=row['id'], product_uuid=row['product_uuid'], product_name=row['name'], reference=row['image_url']))
        bind.execute(sa.text('UPDATE products SET image_url=NULL WHERE id=:id'), {'id': row['id']})


def downgrade():
    raise RuntimeError('Restore the matching pre-upgrade whole-volume capture; never discard photo ownership')
