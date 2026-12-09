"""Explicit date semantics and persistent notification episodes/receipts."""
from alembic import op
import sqlalchemy as sa

revision='d720260001'
down_revision='d820260002'
branch_labels=None
depends_on=None


def upgrade():
    bind=op.get_bind()
    if bind.dialect.name=='sqlite' and not bind.connection.driver_connection.in_transaction:
        bind.exec_driver_sql('BEGIN IMMEDIATE')
    op.add_column('stock_entries',sa.Column('expiry_kind',sa.String(16),nullable=False,server_default='best_before'))
    op.add_column('consumption_log',sa.Column('undo_expiry_kind',sa.String(16)))
    op.add_column('app_settings',sa.Column('notifications_enabled',sa.Boolean(),nullable=False,server_default='0'))
    op.create_table('notification_revisions',sa.Column('key',sa.String(100),primary_key=True),sa.Column('revision',sa.Integer(),nullable=False))
    op.create_table('notification_states',sa.Column('key',sa.String(100),primary_key=True),
        sa.Column('criteria',sa.String(64),nullable=False),sa.Column('active',sa.Boolean(),nullable=False),sa.Column('event_id',sa.String(32),nullable=False))
    op.create_table('notification_events',sa.Column('sequence',sa.Integer(),primary_key=True),
        sa.Column('event_id',sa.String(32),nullable=False,unique=True),sa.Column('kind',sa.String(24),nullable=False),
        sa.Column('created_at',sa.BigInteger(),nullable=False),sa.Column('active',sa.Boolean(),nullable=False),
        sa.Column('payload',sa.JSON(),nullable=False),sqlite_autoincrement=True)
    op.create_index('ix_notification_events_active','notification_events',['active'])
    op.create_table('notification_receipts',sa.Column('consumer',sa.String(80),primary_key=True),
        sa.Column('event_id',sa.String(32),sa.ForeignKey('notification_events.event_id'),primary_key=True),
        sa.Column('acknowledged_at',sa.BigInteger(),nullable=False))


def downgrade():
    raise RuntimeError('Restore matched whole-volume capture; do not discard notification state')
