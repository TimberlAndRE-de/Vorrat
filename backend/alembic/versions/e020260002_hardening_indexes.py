"""Targeted indexes for stock references, active episodes and lifetime paging."""
from alembic import op
revision='e020260002'
down_revision='e020260001_refs'
branch_labels=None
depends_on=None

def upgrade():
    bind=op.get_bind()
    if bind.dialect.name=='sqlite' and not bind.connection.driver_connection.in_transaction:
        bind.exec_driver_sql('BEGIN IMMEDIATE')
    op.create_index('ix_stock_entries_product_id','stock_entries',['product_id'])
    op.create_index('ix_notification_states_active','notification_states',['active'])
    op.create_index('ix_activity_product_lifetime_time','household_activity',['product_uuid','occurred_at','id'])

def downgrade():
    raise RuntimeError('Use the matched old image and verified pre-upgrade whole-data capture')
