"""Household activity with preserved, explicitly unattributed consumption history."""
from alembic import op
import sqlalchemy as sa

revision = 'd620260001'
down_revision = 'a52a8abe125b'
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    if bind.dialect.name == 'sqlite' and not bind.connection.driver_connection.in_transaction:
        bind.exec_driver_sql('BEGIN IMMEDIATE')
    op.create_table('household_activity',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('occurred_at', sa.BigInteger(), nullable=False),
        sa.Column('actor_id', sa.String(36)), sa.Column('actor_name', sa.String(64)),
        sa.Column('kind', sa.String(40), nullable=False), sa.Column('product_id', sa.Integer()),
        sa.Column('batch_id', sa.Integer()), sa.Column('shopping_item_id', sa.Integer()),
        sa.Column('product_name', sa.String()), sa.Column('quantity', sa.Float()), sa.Column('unit', sa.String()),
        sa.Column('before', sa.JSON(), nullable=False), sa.Column('after', sa.JSON(), nullable=False),
        sa.Column('operation_id', sa.String(36), nullable=False), sa.Column('source', sa.String(24), nullable=False),
        sqlite_autoincrement=True)
    for name, fields in [('time', ['occurred_at', 'id']), ('actor_time', ['actor_id', 'occurred_at', 'id']),
                         ('product_time', ['product_id', 'occurred_at', 'id']), ('kind_time', ['kind', 'occurred_at', 'id'])]:
        op.create_index('ix_activity_' + name, 'household_activity', fields)
    op.add_column('consumption_log', sa.Column('activity_id', sa.Integer(), nullable=True))
    # Existing timestamps/quantities are facts. Never invent historical actors.
    op.execute(sa.text('''INSERT INTO household_activity
        (id,occurred_at,kind,product_id,product_name,quantity,unit,"before","after",operation_id,source)
        SELECT c.id, CAST(strftime('%s',substr(c.created_at,1,19)) AS INTEGER)*1000000 +
        CASE WHEN substr(c.created_at,20,1)='.'
             THEN CAST(substr(substr(c.created_at,21) || '000000',1,6) AS INTEGER) ELSE 0 END,
        CASE WHEN c.reason='used' THEN 'stock_consumed' ELSE 'stock_discarded' END,
        c.product_id,p.name,c.amount,c.quantity_unit,'{}',json_object('price',c.price,'reason',c.reason),'legacy-' || c.id,'legacy'
        FROM consumption_log c LEFT JOIN products p ON p.id=c.product_id'''))
    op.execute('UPDATE consumption_log SET activity_id=id')


def downgrade():
    # Destructive audit removal is never an implicit rollback mechanism.
    raise RuntimeError('Restore the matching pre-upgrade whole-volume backup for rollback')
