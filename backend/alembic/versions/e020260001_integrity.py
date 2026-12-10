"""Add durable mutation identities/revisions and retain historical records."""
from alembic import op
import sqlalchemy as sa
import uuid

revision='e020260001'
down_revision='d720260001'
branch_labels=None
depends_on=None


def upgrade():
    bind=op.get_bind()
    if bind.dialect.name=='sqlite' and not bind.connection.driver_connection.in_transaction:
        bind.exec_driver_sql('BEGIN IMMEDIATE')
    for table in ('products','stock_entries','shopping_list_items'):
        op.add_column(table,sa.Column('revision',sa.Integer(),nullable=False,server_default='1'))
    op.add_column('products',sa.Column('is_deleted',sa.Boolean(),nullable=False,server_default='0'))
    for table,column in [('shopping_list_items','item_uuid'),('consumption_log','operation_uuid'),('locations','location_uuid')]:
        op.add_column(table,sa.Column(column,sa.String(36)))
        for (identifier,) in bind.execute(sa.text('SELECT id FROM '+table)):
            bind.execute(sa.text(f'UPDATE {table} SET {column}=:uuid WHERE id=:id'),{'uuid':str(uuid.uuid4()),'id':identifier})
        op.create_index('ix_'+table+'_'+column,table,[column],unique=True)
    op.add_column('consumption_log',sa.Column('undo_location_uuid',sa.String(36)))
    op.add_column('consumption_log',sa.Column('product_uuid',sa.String(36)))
    op.add_column('consumption_log',sa.Column('product_name_snapshot',sa.String()))
    op.add_column('consumption_log',sa.Column('undone',sa.Boolean(),nullable=False,server_default='0'))
    op.add_column('consumption_log',sa.Column('restored_batch_uuid',sa.String(36)))
    op.add_column('household_activity',sa.Column('product_uuid',sa.String(36)))
    op.create_index('ix_household_activity_product_uuid','household_activity',['product_uuid'])
    # Prior merges/renames cannot be reconstructed: leave legacy origin/name
    # unknown. In particular, do not enable legacy Undo by inventing provenance.


def downgrade():
    raise RuntimeError('Use matched old image and verified pre-upgrade whole-data capture')
