"""Baseline: the schema as of v0.2.

Frozen on purpose: later changes go in new revisions, never here. A database created
before migrations existed (by ``create_all``) is stamped at this revision on startup.

Revision ID: 0001
Revises:
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

import app.db.types

revision = '0001'
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.create_table('forecasts',
    sa.Column('symbol', sa.String(length=32), nullable=False),
    sa.Column('variant', sa.String(length=16), nullable=False),
    sa.Column('made_on', sa.String(length=10), nullable=False),
    sa.Column('horizon_days', sa.Integer(), nullable=False),
    sa.Column('price_at', app.db.types.Money(length=64), nullable=False),
    sa.Column('band_pct', app.db.types.Money(length=64), nullable=False),
    sa.Column('p_up', app.db.types.Money(length=64), nullable=False),
    sa.Column('p_flat', app.db.types.Money(length=64), nullable=False),
    sa.Column('p_down', app.db.types.Money(length=64), nullable=False),
    sa.Column('predicted', sa.String(length=8), nullable=False),
    sa.Column('due_at', app.db.types.UTCDateTime(timezone=True), nullable=False),
    sa.Column('outcome', sa.String(length=8), nullable=True),
    sa.Column('price_after', app.db.types.Money(length=64), nullable=True),
    sa.Column('resolved_at', app.db.types.UTCDateTime(timezone=True), nullable=True),
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('created_at', app.db.types.UTCDateTime(timezone=True), nullable=False),
    sa.Column('updated_at', app.db.types.UTCDateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_forecasts')),
    sa.UniqueConstraint('symbol', 'variant', 'made_on', name='symbol_variant_day')
    )
    with op.batch_alter_table('forecasts', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_forecasts_due_at'), ['due_at'], unique=False)
        batch_op.create_index(batch_op.f('ix_forecasts_symbol'), ['symbol'], unique=False)

    op.create_table('news_articles',
    sa.Column('dedupe_key', sa.String(length=64), nullable=False),
    sa.Column('source', sa.String(length=80), nullable=False),
    sa.Column('title', sa.String(length=300), nullable=False),
    sa.Column('url', sa.String(length=800), nullable=True),
    sa.Column('summary', sa.Text(), nullable=False),
    sa.Column('published_at', app.db.types.UTCDateTime(timezone=True), nullable=True),
    sa.Column('fetched_at', app.db.types.UTCDateTime(timezone=True), nullable=False),
    sa.Column('coins', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=False),
    sa.Column('analyzed_at', app.db.types.UTCDateTime(timezone=True), nullable=True),
    sa.Column('impact', sa.Integer(), nullable=True),
    sa.Column('direction', sa.String(length=8), nullable=True),
    sa.Column('main_coin', sa.String(length=32), nullable=True),
    sa.Column('summary_tr', sa.Text(), nullable=False),
    sa.Column('analysis_model', sa.String(length=64), nullable=False),
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('created_at', app.db.types.UTCDateTime(timezone=True), nullable=False),
    sa.Column('updated_at', app.db.types.UTCDateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_news_articles')),
    sa.UniqueConstraint('dedupe_key', name=op.f('uq_news_articles_dedupe_key'))
    )
    with op.batch_alter_table('news_articles', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_news_articles_analyzed_at'), ['analyzed_at'], unique=False)
        batch_op.create_index(batch_op.f('ix_news_articles_fetched_at'), ['fetched_at'], unique=False)
        batch_op.create_index(batch_op.f('ix_news_articles_published_at'), ['published_at'], unique=False)

    op.create_table('tokens',
    sa.Column('symbol', sa.String(length=32), nullable=False),
    sa.Column('name', sa.String(length=120), nullable=False),
    sa.Column('chain', sa.String(length=32), nullable=False),
    sa.Column('contract_address', sa.String(length=64), nullable=True),
    sa.Column('coingecko_id', sa.String(length=120), nullable=True),
    sa.Column('defillama_slug', sa.String(length=120), nullable=True),
    sa.Column('snapshot_space', sa.String(length=120), nullable=True),
    sa.Column('cex_symbol', sa.String(length=64), nullable=True),
    sa.Column('dex_pair_address', sa.String(length=42), nullable=True),
    sa.Column('dex_quote_address', sa.String(length=42), nullable=True),
    sa.Column('circulating_supply', app.db.types.Money(length=64), nullable=True),
    sa.Column('market_cap_usd', app.db.types.Money(length=64), nullable=True),
    sa.Column('price_usd', app.db.types.Money(length=64), nullable=True),
    sa.Column('is_tracked', sa.Boolean(), nullable=False),
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('created_at', app.db.types.UTCDateTime(timezone=True), nullable=False),
    sa.Column('updated_at', app.db.types.UTCDateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_tokens')),
    sa.UniqueConstraint('symbol', 'chain', name='symbol_chain')
    )
    with op.batch_alter_table('tokens', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_tokens_symbol'), ['symbol'], unique=False)

    op.create_table('users',
    sa.Column('email', sa.String(length=320), nullable=False),
    sa.Column('password_hash', sa.String(length=255), nullable=False),
    sa.Column('is_active', sa.Boolean(), nullable=False),
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('created_at', app.db.types.UTCDateTime(timezone=True), nullable=False),
    sa.Column('updated_at', app.db.types.UTCDateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_users'))
    )
    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_users_email'), ['email'], unique=True)

    op.create_table('audit_findings',
    sa.Column('token_id', sa.String(length=36), nullable=False),
    sa.Column('auditor', sa.String(length=80), nullable=False),
    sa.Column('severity', sa.Enum('info', 'low', 'medium', 'high', 'critical', name='findingseverity', native_enum=False, length=32), nullable=False),
    sa.Column('title', sa.String(length=300), nullable=False),
    sa.Column('description', sa.Text(), nullable=False),
    sa.Column('is_resolved', sa.Boolean(), nullable=False),
    sa.Column('report_url', sa.String(length=500), nullable=True),
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('created_at', app.db.types.UTCDateTime(timezone=True), nullable=False),
    sa.Column('updated_at', app.db.types.UTCDateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['token_id'], ['tokens.id'], name=op.f('fk_audit_findings_token_id_tokens'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_audit_findings'))
    )
    with op.batch_alter_table('audit_findings', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_audit_findings_severity'), ['severity'], unique=False)
        batch_op.create_index(batch_op.f('ix_audit_findings_token_id'), ['token_id'], unique=False)

    op.create_table('audit_logs',
    sa.Column('user_id', sa.String(length=36), nullable=True),
    sa.Column('action', sa.String(length=64), nullable=False),
    sa.Column('detail', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=False),
    sa.Column('created_at', app.db.types.UTCDateTime(timezone=True), nullable=False),
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_audit_logs_user_id_users'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_audit_logs'))
    )
    with op.batch_alter_table('audit_logs', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_audit_logs_action'), ['action'], unique=False)
        batch_op.create_index(batch_op.f('ix_audit_logs_created_at'), ['created_at'], unique=False)
        batch_op.create_index(batch_op.f('ix_audit_logs_user_id'), ['user_id'], unique=False)

    op.create_table('bot_reports',
    sa.Column('user_id', sa.String(length=36), nullable=False),
    sa.Column('period_start', app.db.types.UTCDateTime(timezone=True), nullable=False),
    sa.Column('period_end', app.db.types.UTCDateTime(timezone=True), nullable=False),
    sa.Column('body_tr', sa.Text(), nullable=False),
    sa.Column('model', sa.String(length=64), nullable=False),
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('created_at', app.db.types.UTCDateTime(timezone=True), nullable=False),
    sa.Column('updated_at', app.db.types.UTCDateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_bot_reports_user_id_users'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_bot_reports'))
    )
    with op.batch_alter_table('bot_reports', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_bot_reports_user_id'), ['user_id'], unique=False)

    op.create_table('dao_proposals',
    sa.Column('token_id', sa.String(length=36), nullable=False),
    sa.Column('external_id', sa.String(length=128), nullable=False),
    sa.Column('title', sa.String(length=300), nullable=False),
    sa.Column('summary', sa.Text(), nullable=False),
    sa.Column('state', sa.Enum('active', 'passed', 'rejected', 'closed', name='proposalstate', native_enum=False, length=32), nullable=False),
    sa.Column('category', sa.String(length=32), nullable=False),
    sa.Column('approval_ratio', app.db.types.Money(length=64), nullable=False),
    sa.Column('total_votes', app.db.types.Money(length=64), nullable=False),
    sa.Column('ends_at', app.db.types.UTCDateTime(timezone=True), nullable=True),
    sa.Column('url', sa.String(length=500), nullable=True),
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('created_at', app.db.types.UTCDateTime(timezone=True), nullable=False),
    sa.Column('updated_at', app.db.types.UTCDateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['token_id'], ['tokens.id'], name=op.f('fk_dao_proposals_token_id_tokens'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_dao_proposals')),
    sa.UniqueConstraint('external_id', name=op.f('uq_dao_proposals_external_id'))
    )
    with op.batch_alter_table('dao_proposals', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_dao_proposals_token_id'), ['token_id'], unique=False)

    op.create_table('dex_wallet_configs',
    sa.Column('user_id', sa.String(length=36), nullable=False),
    sa.Column('label', sa.String(length=80), nullable=False),
    sa.Column('chain_id', sa.Integer(), nullable=False),
    sa.Column('address', sa.String(length=42), nullable=False),
    sa.Column('private_key_enc', sa.String(length=1024), nullable=False),
    sa.Column('router_address', sa.String(length=42), nullable=False),
    sa.Column('max_slippage_bps', sa.Integer(), nullable=False),
    sa.Column('max_gas_gwei', app.db.types.Money(length=64), nullable=False),
    sa.Column('is_active', sa.Boolean(), nullable=False),
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('created_at', app.db.types.UTCDateTime(timezone=True), nullable=False),
    sa.Column('updated_at', app.db.types.UTCDateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_dex_wallet_configs_user_id_users'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_dex_wallet_configs')),
    sa.UniqueConstraint('user_id', 'chain_id', 'address', name='user_chain_addr')
    )
    with op.batch_alter_table('dex_wallet_configs', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_dex_wallet_configs_user_id'), ['user_id'], unique=False)

    op.create_table('document_chunks',
    sa.Column('token_id', sa.String(length=36), nullable=True),
    sa.Column('source_type', sa.Enum('audit', 'gitbook', 'whitepaper', 'governance', 'news', name='documentsourcetype', native_enum=False, length=32), nullable=False),
    sa.Column('source_uri', sa.String(length=1000), nullable=False),
    sa.Column('title', sa.String(length=300), nullable=False),
    sa.Column('document_hash', sa.String(length=64), nullable=False),
    sa.Column('chunk_index', sa.Integer(), nullable=False),
    sa.Column('embedding_model', sa.String(length=80), nullable=False),
    sa.Column('content', sa.Text(), nullable=False),
    sa.Column('embedding', app.db.types.EmbeddingVector(768), nullable=False),
    sa.Column('meta', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=False),
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('created_at', app.db.types.UTCDateTime(timezone=True), nullable=False),
    sa.Column('updated_at', app.db.types.UTCDateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['token_id'], ['tokens.id'], name=op.f('fk_document_chunks_token_id_tokens'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_document_chunks')),
    sa.UniqueConstraint('document_hash', 'embedding_model', 'chunk_index', name='document_position')
    )
    with op.batch_alter_table('document_chunks', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_document_chunks_document_hash'), ['document_hash'], unique=False)
        batch_op.create_index('ix_document_chunks_embedding_hnsw', ['embedding'], unique=False, postgresql_using='hnsw', postgresql_with={'m': 16, 'ef_construction': 64}, postgresql_ops={'embedding': 'vector_cosine_ops'})
        batch_op.create_index(batch_op.f('ix_document_chunks_embedding_model'), ['embedding_model'], unique=False)
        batch_op.create_index(batch_op.f('ix_document_chunks_token_id'), ['token_id'], unique=False)

    op.create_table('news_outcomes',
    sa.Column('article_id', sa.String(length=36), nullable=True),
    sa.Column('symbol', sa.String(length=32), nullable=False),
    sa.Column('direction', sa.String(length=8), nullable=False),
    sa.Column('impact', sa.Integer(), nullable=False),
    sa.Column('title', sa.String(length=300), nullable=False),
    sa.Column('source', sa.String(length=80), nullable=False),
    sa.Column('entry_at', app.db.types.UTCDateTime(timezone=True), nullable=False),
    sa.Column('entry_price', app.db.types.Money(length=64), nullable=True),
    sa.Column('price_1h', app.db.types.Money(length=64), nullable=True),
    sa.Column('price_4h', app.db.types.Money(length=64), nullable=True),
    sa.Column('price_24h', app.db.types.Money(length=64), nullable=True),
    sa.Column('status', sa.String(length=8), nullable=False),
    sa.Column('resolved_at', app.db.types.UTCDateTime(timezone=True), nullable=True),
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('created_at', app.db.types.UTCDateTime(timezone=True), nullable=False),
    sa.Column('updated_at', app.db.types.UTCDateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['article_id'], ['news_articles.id'], name=op.f('fk_news_outcomes_article_id_news_articles'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_news_outcomes')),
    sa.UniqueConstraint('article_id', name=op.f('uq_news_outcomes_article_id'))
    )
    with op.batch_alter_table('news_outcomes', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_news_outcomes_entry_at'), ['entry_at'], unique=False)
        batch_op.create_index(batch_op.f('ix_news_outcomes_impact'), ['impact'], unique=False)
        batch_op.create_index(batch_op.f('ix_news_outcomes_status'), ['status'], unique=False)
        batch_op.create_index(batch_op.f('ix_news_outcomes_symbol'), ['symbol'], unique=False)

    op.create_table('notification_channels',
    sa.Column('user_id', sa.String(length=36), nullable=False),
    sa.Column('kind', sa.Enum('webhook', 'telegram', name='notificationkind', native_enum=False, length=32), nullable=False),
    sa.Column('label', sa.String(length=80), nullable=False),
    sa.Column('target_enc', sa.String(length=1024), nullable=False),
    sa.Column('signing_secret_enc', sa.String(length=512), nullable=True),
    sa.Column('is_active', sa.Boolean(), nullable=False),
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('created_at', app.db.types.UTCDateTime(timezone=True), nullable=False),
    sa.Column('updated_at', app.db.types.UTCDateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_notification_channels_user_id_users'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_notification_channels'))
    )
    with op.batch_alter_table('notification_channels', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_notification_channels_user_id'), ['user_id'], unique=False)

    op.create_table('price_alerts',
    sa.Column('user_id', sa.String(length=36), nullable=False),
    sa.Column('symbol', sa.String(length=32), nullable=False),
    sa.Column('direction', sa.String(length=8), nullable=False),
    sa.Column('price', app.db.types.Money(length=64), nullable=False),
    sa.Column('note', sa.String(length=140), nullable=False),
    sa.Column('is_active', sa.Boolean(), nullable=False),
    sa.Column('triggered_at', app.db.types.UTCDateTime(timezone=True), nullable=True),
    sa.Column('triggered_price', app.db.types.Money(length=64), nullable=True),
    sa.Column('delivered', sa.Integer(), nullable=True),
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('created_at', app.db.types.UTCDateTime(timezone=True), nullable=False),
    sa.Column('updated_at', app.db.types.UTCDateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_price_alerts_user_id_users'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_price_alerts'))
    )
    with op.batch_alter_table('price_alerts', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_price_alerts_is_active'), ['is_active'], unique=False)
        batch_op.create_index(batch_op.f('ix_price_alerts_symbol'), ['symbol'], unique=False)
        batch_op.create_index(batch_op.f('ix_price_alerts_user_id'), ['user_id'], unique=False)

    op.create_table('risk_profiles',
    sa.Column('user_id', sa.String(length=36), nullable=False),
    sa.Column('auto_trade_enabled', sa.Boolean(), nullable=False),
    sa.Column('kill_switch_active', sa.Boolean(), nullable=False),
    sa.Column('kill_switch_at', app.db.types.UTCDateTime(timezone=True), nullable=True),
    sa.Column('max_capital_per_trade', app.db.types.Money(length=64), nullable=False),
    sa.Column('max_leverage', sa.Integer(), nullable=False),
    sa.Column('stop_loss_pct', app.db.types.Money(length=64), nullable=False),
    sa.Column('tp1_pct', app.db.types.Money(length=64), nullable=False),
    sa.Column('tp2_pct', app.db.types.Money(length=64), nullable=False),
    sa.Column('tp1_fraction', app.db.types.Money(length=64), nullable=False),
    sa.Column('trailing_stop_pct', app.db.types.Money(length=64), nullable=True),
    sa.Column('max_slippage_bps', sa.Integer(), nullable=False),
    sa.Column('daily_loss_limit_pct', app.db.types.Money(length=64), nullable=False),
    sa.Column('max_open_positions', sa.Integer(), nullable=False),
    sa.Column('min_signal_score', sa.Integer(), nullable=False),
    sa.Column('dex_max_pool_share', app.db.types.Money(length=64), nullable=False),
    sa.Column('news_trading_enabled', sa.Boolean(), nullable=False),
    sa.Column('min_news_impact', sa.Integer(), nullable=False),
    sa.Column('approval_mode', sa.String(length=16), nullable=False),
    sa.Column('approval_above_margin_usd', app.db.types.Money(length=64), nullable=False),
    sa.Column('approval_above_leverage', sa.Integer(), nullable=False),
    sa.Column('created_at', app.db.types.UTCDateTime(timezone=True), nullable=False),
    sa.Column('updated_at', app.db.types.UTCDateTime(timezone=True), nullable=False),
    sa.CheckConstraint("approval_mode IN ('auto', 'always', 'threshold')", name=op.f('ck_risk_profiles_approval_mode_values')),
    sa.CheckConstraint('CAST(dex_max_pool_share AS REAL) <= 0.03', name=op.f('ck_risk_profiles_pool_share_ceiling')),
    sa.CheckConstraint('CAST(max_capital_per_trade AS REAL) <= 0.05', name=op.f('ck_risk_profiles_capital_ceiling')),
    sa.CheckConstraint('max_leverage BETWEEN 1 AND 5', name=op.f('ck_risk_profiles_leverage_ceiling')),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_risk_profiles_user_id_users'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('user_id', name=op.f('pk_risk_profiles'))
    )
    op.create_table('signal_events',
    sa.Column('dedupe_key', sa.String(length=160), nullable=False),
    sa.Column('token_id', sa.String(length=36), nullable=False),
    sa.Column('event_type', sa.Enum('token_unlock', 'dao_proposal', 'audit_finding', 'whale_transfer', 'treasury_move', 'liquidity_change', name='signaleventtype', native_enum=False, length=32), nullable=False),
    sa.Column('direction', sa.Enum('long', 'short', 'neutral', name='signaldirection', native_enum=False, length=32), nullable=False),
    sa.Column('status', sa.Enum('detected', 'awaiting_confirmation', 'confirmed', 'executed', 'rejected', 'expired', name='signalstatus', native_enum=False, length=32), nullable=False),
    sa.Column('source', sa.String(length=64), nullable=False),
    sa.Column('title', sa.String(length=300), nullable=False),
    sa.Column('payload', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=False),
    sa.Column('rule_score', sa.Integer(), nullable=False),
    sa.Column('llm_sentiment', sa.Integer(), nullable=True),
    sa.Column('llm_risk_level', sa.Enum('low', 'medium', 'high', 'critical', name='risklevel', native_enum=False, length=32), nullable=True),
    sa.Column('llm_summary', sa.Text(), nullable=True),
    sa.Column('llm_citations', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=False),
    sa.Column('composite_score', sa.Integer(), nullable=False),
    sa.Column('baseline_price', app.db.types.Money(length=64), nullable=True),
    sa.Column('last_price', app.db.types.Money(length=64), nullable=True),
    sa.Column('price_move', app.db.types.Money(length=64), nullable=True),
    sa.Column('net_flow', app.db.types.Money(length=64), nullable=True),
    sa.Column('confirmed_at', app.db.types.UTCDateTime(timezone=True), nullable=True),
    sa.Column('expires_at', app.db.types.UTCDateTime(timezone=True), nullable=True),
    sa.Column('rejection_reason', sa.String(length=300), nullable=True),
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('created_at', app.db.types.UTCDateTime(timezone=True), nullable=False),
    sa.Column('updated_at', app.db.types.UTCDateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['token_id'], ['tokens.id'], name=op.f('fk_signal_events_token_id_tokens'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_signal_events')),
    sa.UniqueConstraint('dedupe_key', name=op.f('uq_signal_events_dedupe_key'))
    )
    with op.batch_alter_table('signal_events', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_signal_events_event_type'), ['event_type'], unique=False)
        batch_op.create_index(batch_op.f('ix_signal_events_expires_at'), ['expires_at'], unique=False)
        batch_op.create_index(batch_op.f('ix_signal_events_status'), ['status'], unique=False)
        batch_op.create_index(batch_op.f('ix_signal_events_token_id'), ['token_id'], unique=False)

    op.create_table('token_unlocks',
    sa.Column('token_id', sa.String(length=36), nullable=False),
    sa.Column('unlock_at', app.db.types.UTCDateTime(timezone=True), nullable=False),
    sa.Column('category', sa.String(length=32), nullable=False),
    sa.Column('amount_tokens', app.db.types.Money(length=64), nullable=False),
    sa.Column('value_usd', app.db.types.Money(length=64), nullable=False),
    sa.Column('source', sa.String(length=64), nullable=False),
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('created_at', app.db.types.UTCDateTime(timezone=True), nullable=False),
    sa.Column('updated_at', app.db.types.UTCDateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['token_id'], ['tokens.id'], name=op.f('fk_token_unlocks_token_id_tokens'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_token_unlocks')),
    sa.UniqueConstraint('token_id', 'unlock_at', 'category', name='token_time_category')
    )
    with op.batch_alter_table('token_unlocks', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_token_unlocks_token_id'), ['token_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_token_unlocks_unlock_at'), ['unlock_at'], unique=False)

    op.create_table('user_exchange_keys',
    sa.Column('user_id', sa.String(length=36), nullable=False),
    sa.Column('exchange', sa.Enum('binance', 'bybit', 'okx', 'gate', name='exchange', native_enum=False, length=32), nullable=False),
    sa.Column('label', sa.String(length=80), nullable=False),
    sa.Column('api_key_enc', sa.String(length=1024), nullable=False),
    sa.Column('api_secret_enc', sa.String(length=1024), nullable=False),
    sa.Column('passphrase_enc', sa.String(length=1024), nullable=True),
    sa.Column('key_fingerprint', sa.String(length=16), nullable=False),
    sa.Column('key_preview', sa.String(length=32), nullable=False),
    sa.Column('permissions', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=False),
    sa.Column('can_withdraw', sa.Boolean(), nullable=False),
    sa.Column('validated_at', app.db.types.UTCDateTime(timezone=True), nullable=True),
    sa.Column('is_active', sa.Boolean(), nullable=False),
    sa.Column('environment', sa.String(length=8), nullable=False),
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('created_at', app.db.types.UTCDateTime(timezone=True), nullable=False),
    sa.Column('updated_at', app.db.types.UTCDateTime(timezone=True), nullable=False),
    sa.CheckConstraint("environment IN ('testnet', 'live')", name=op.f('ck_user_exchange_keys_key_environment')),
    sa.CheckConstraint('can_withdraw = false', name=op.f('ck_user_exchange_keys_no_withdraw_keys')),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_user_exchange_keys_user_id_users'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_user_exchange_keys')),
    sa.UniqueConstraint('user_id', 'exchange', 'label', name='user_exchange_label')
    )
    with op.batch_alter_table('user_exchange_keys', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_user_exchange_keys_user_id'), ['user_id'], unique=False)

    op.create_table('positions',
    sa.Column('user_id', sa.String(length=36), nullable=False),
    sa.Column('signal_id', sa.String(length=36), nullable=True),
    sa.Column('venue_type', sa.Enum('cex', 'dex', name='venuetype', native_enum=False, length=32), nullable=False),
    sa.Column('venue', sa.String(length=32), nullable=False),
    sa.Column('credential_id', sa.String(length=36), nullable=True),
    sa.Column('symbol', sa.String(length=64), nullable=False),
    sa.Column('direction', sa.Enum('long', 'short', 'neutral', name='signaldirection', native_enum=False, length=32), nullable=False),
    sa.Column('status', sa.Enum('open', 'closed', name='positionstatus', native_enum=False, length=32), nullable=False),
    sa.Column('entry_price', app.db.types.Money(length=64), nullable=False),
    sa.Column('amount', app.db.types.Money(length=64), nullable=False),
    sa.Column('remaining_amount', app.db.types.Money(length=64), nullable=False),
    sa.Column('leverage', sa.Integer(), nullable=False),
    sa.Column('margin_usd', app.db.types.Money(length=64), nullable=False),
    sa.Column('stop_price', app.db.types.Money(length=64), nullable=False),
    sa.Column('watermark_price', app.db.types.Money(length=64), nullable=False),
    sa.Column('trailing_stop_pct', app.db.types.Money(length=64), nullable=True),
    sa.Column('tp1_price', app.db.types.Money(length=64), nullable=True),
    sa.Column('tp2_price', app.db.types.Money(length=64), nullable=True),
    sa.Column('tp1_amount', app.db.types.Money(length=64), nullable=True),
    sa.Column('tp1_filled', sa.Boolean(), nullable=False),
    sa.Column('realized_pnl_usd', app.db.types.Money(length=64), nullable=False),
    sa.Column('fees_usd', app.db.types.Money(length=64), nullable=False),
    sa.Column('close_reason', sa.String(length=64), nullable=True),
    sa.Column('opened_at', app.db.types.UTCDateTime(timezone=True), nullable=False),
    sa.Column('closed_at', app.db.types.UTCDateTime(timezone=True), nullable=True),
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('created_at', app.db.types.UTCDateTime(timezone=True), nullable=False),
    sa.Column('updated_at', app.db.types.UTCDateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['signal_id'], ['signal_events.id'], name=op.f('fk_positions_signal_id_signal_events'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_positions_user_id_users'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_positions'))
    )
    with op.batch_alter_table('positions', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_positions_closed_at'), ['closed_at'], unique=False)
        batch_op.create_index(batch_op.f('ix_positions_signal_id'), ['signal_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_positions_status'), ['status'], unique=False)
        batch_op.create_index(batch_op.f('ix_positions_symbol'), ['symbol'], unique=False)
        batch_op.create_index(batch_op.f('ix_positions_user_id'), ['user_id'], unique=False)

    op.create_table('bot_decisions',
    sa.Column('user_id', sa.String(length=36), nullable=False),
    sa.Column('article_id', sa.String(length=36), nullable=True),
    sa.Column('symbol', sa.String(length=32), nullable=False),
    sa.Column('direction', sa.String(length=8), nullable=False),
    sa.Column('leverage', sa.Integer(), nullable=False),
    sa.Column('confidence', sa.Integer(), nullable=False),
    sa.Column('margin_usd', app.db.types.Money(length=64), nullable=True),
    sa.Column('reasoning_tr', sa.Text(), nullable=False),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('reason', sa.String(length=300), nullable=False),
    sa.Column('position_id', sa.String(length=36), nullable=True),
    sa.Column('model', sa.String(length=64), nullable=False),
    sa.Column('expires_at', app.db.types.UTCDateTime(timezone=True), nullable=True),
    sa.Column('decided_at', app.db.types.UTCDateTime(timezone=True), nullable=True),
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('created_at', app.db.types.UTCDateTime(timezone=True), nullable=False),
    sa.Column('updated_at', app.db.types.UTCDateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['article_id'], ['news_articles.id'], name=op.f('fk_bot_decisions_article_id_news_articles'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['position_id'], ['positions.id'], name=op.f('fk_bot_decisions_position_id_positions'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_bot_decisions_user_id_users'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_bot_decisions'))
    )
    with op.batch_alter_table('bot_decisions', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_bot_decisions_article_id'), ['article_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_bot_decisions_status'), ['status'], unique=False)
        batch_op.create_index(batch_op.f('ix_bot_decisions_symbol'), ['symbol'], unique=False)
        batch_op.create_index(batch_op.f('ix_bot_decisions_user_id'), ['user_id'], unique=False)

    op.create_table('trade_orders',
    sa.Column('client_order_id', sa.String(length=64), nullable=False),
    sa.Column('user_id', sa.String(length=36), nullable=False),
    sa.Column('signal_id', sa.String(length=36), nullable=True),
    sa.Column('position_id', sa.String(length=36), nullable=True),
    sa.Column('parent_order_id', sa.String(length=36), nullable=True),
    sa.Column('venue_type', sa.Enum('cex', 'dex', name='venuetype', native_enum=False, length=32), nullable=False),
    sa.Column('venue', sa.String(length=32), nullable=False),
    sa.Column('execution_mode', sa.String(length=16), nullable=False),
    sa.Column('symbol', sa.String(length=64), nullable=False),
    sa.Column('side', sa.Enum('buy', 'sell', name='orderside', native_enum=False, length=32), nullable=False),
    sa.Column('role', sa.Enum('entry', 'stop_loss', 'take_profit', 'close', name='orderrole', native_enum=False, length=32), nullable=False),
    sa.Column('order_type', sa.Enum('market', 'limit', 'swap', name='ordertype', native_enum=False, length=32), nullable=False),
    sa.Column('status', sa.Enum('pending', 'open', 'filled', 'partially_filled', 'canceled', 'rejected', 'failed', name='orderstatus', native_enum=False, length=32), nullable=False),
    sa.Column('amount', app.db.types.Money(length=64), nullable=False),
    sa.Column('price', app.db.types.Money(length=64), nullable=True),
    sa.Column('trigger_price', app.db.types.Money(length=64), nullable=True),
    sa.Column('filled_amount', app.db.types.Money(length=64), nullable=False),
    sa.Column('avg_fill_price', app.db.types.Money(length=64), nullable=True),
    sa.Column('external_order_id', sa.String(length=128), nullable=True),
    sa.Column('tx_hash', sa.String(length=66), nullable=True),
    sa.Column('error', sa.String(length=500), nullable=True),
    sa.Column('meta', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=False),
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('created_at', app.db.types.UTCDateTime(timezone=True), nullable=False),
    sa.Column('updated_at', app.db.types.UTCDateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['parent_order_id'], ['trade_orders.id'], name=op.f('fk_trade_orders_parent_order_id_trade_orders'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['position_id'], ['positions.id'], name=op.f('fk_trade_orders_position_id_positions'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['signal_id'], ['signal_events.id'], name=op.f('fk_trade_orders_signal_id_signal_events'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_trade_orders_user_id_users'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_trade_orders')),
    sa.UniqueConstraint('client_order_id', name=op.f('uq_trade_orders_client_order_id'))
    )
    with op.batch_alter_table('trade_orders', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_trade_orders_position_id'), ['position_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_trade_orders_signal_id'), ['signal_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_trade_orders_status'), ['status'], unique=False)
        batch_op.create_index(batch_op.f('ix_trade_orders_symbol'), ['symbol'], unique=False)
        batch_op.create_index(batch_op.f('ix_trade_orders_user_id'), ['user_id'], unique=False)



def downgrade() -> None:
    with op.batch_alter_table('trade_orders', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_trade_orders_user_id'))
        batch_op.drop_index(batch_op.f('ix_trade_orders_symbol'))
        batch_op.drop_index(batch_op.f('ix_trade_orders_status'))
        batch_op.drop_index(batch_op.f('ix_trade_orders_signal_id'))
        batch_op.drop_index(batch_op.f('ix_trade_orders_position_id'))

    op.drop_table('trade_orders')
    with op.batch_alter_table('bot_decisions', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_bot_decisions_user_id'))
        batch_op.drop_index(batch_op.f('ix_bot_decisions_symbol'))
        batch_op.drop_index(batch_op.f('ix_bot_decisions_status'))
        batch_op.drop_index(batch_op.f('ix_bot_decisions_article_id'))

    op.drop_table('bot_decisions')
    with op.batch_alter_table('positions', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_positions_user_id'))
        batch_op.drop_index(batch_op.f('ix_positions_symbol'))
        batch_op.drop_index(batch_op.f('ix_positions_status'))
        batch_op.drop_index(batch_op.f('ix_positions_signal_id'))
        batch_op.drop_index(batch_op.f('ix_positions_closed_at'))

    op.drop_table('positions')
    with op.batch_alter_table('user_exchange_keys', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_user_exchange_keys_user_id'))

    op.drop_table('user_exchange_keys')
    with op.batch_alter_table('token_unlocks', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_token_unlocks_unlock_at'))
        batch_op.drop_index(batch_op.f('ix_token_unlocks_token_id'))

    op.drop_table('token_unlocks')
    with op.batch_alter_table('signal_events', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_signal_events_token_id'))
        batch_op.drop_index(batch_op.f('ix_signal_events_status'))
        batch_op.drop_index(batch_op.f('ix_signal_events_expires_at'))
        batch_op.drop_index(batch_op.f('ix_signal_events_event_type'))

    op.drop_table('signal_events')
    op.drop_table('risk_profiles')
    with op.batch_alter_table('price_alerts', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_price_alerts_user_id'))
        batch_op.drop_index(batch_op.f('ix_price_alerts_symbol'))
        batch_op.drop_index(batch_op.f('ix_price_alerts_is_active'))

    op.drop_table('price_alerts')
    with op.batch_alter_table('notification_channels', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_notification_channels_user_id'))

    op.drop_table('notification_channels')
    with op.batch_alter_table('news_outcomes', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_news_outcomes_symbol'))
        batch_op.drop_index(batch_op.f('ix_news_outcomes_status'))
        batch_op.drop_index(batch_op.f('ix_news_outcomes_impact'))
        batch_op.drop_index(batch_op.f('ix_news_outcomes_entry_at'))

    op.drop_table('news_outcomes')
    with op.batch_alter_table('document_chunks', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_document_chunks_token_id'))
        batch_op.drop_index(batch_op.f('ix_document_chunks_embedding_model'))
        batch_op.drop_index('ix_document_chunks_embedding_hnsw', postgresql_using='hnsw', postgresql_with={'m': 16, 'ef_construction': 64}, postgresql_ops={'embedding': 'vector_cosine_ops'})
        batch_op.drop_index(batch_op.f('ix_document_chunks_document_hash'))

    op.drop_table('document_chunks')
    with op.batch_alter_table('dex_wallet_configs', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_dex_wallet_configs_user_id'))

    op.drop_table('dex_wallet_configs')
    with op.batch_alter_table('dao_proposals', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_dao_proposals_token_id'))

    op.drop_table('dao_proposals')
    with op.batch_alter_table('bot_reports', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_bot_reports_user_id'))

    op.drop_table('bot_reports')
    with op.batch_alter_table('audit_logs', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_audit_logs_user_id'))
        batch_op.drop_index(batch_op.f('ix_audit_logs_created_at'))
        batch_op.drop_index(batch_op.f('ix_audit_logs_action'))

    op.drop_table('audit_logs')
    with op.batch_alter_table('audit_findings', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_audit_findings_token_id'))
        batch_op.drop_index(batch_op.f('ix_audit_findings_severity'))

    op.drop_table('audit_findings')
    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_users_email'))

    op.drop_table('users')
    with op.batch_alter_table('tokens', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_tokens_symbol'))

    op.drop_table('tokens')
    with op.batch_alter_table('news_articles', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_news_articles_published_at'))
        batch_op.drop_index(batch_op.f('ix_news_articles_fetched_at'))
        batch_op.drop_index(batch_op.f('ix_news_articles_analyzed_at'))

    op.drop_table('news_articles')
    with op.batch_alter_table('forecasts', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_forecasts_symbol'))
        batch_op.drop_index(batch_op.f('ix_forecasts_due_at'))

    op.drop_table('forecasts')
