from alembic import context
from sqlalchemy import create_engine, pool
from sqlalchemy.engine import URL

from schedora.academics.management_models import AcademicChange
from schedora.academics.models import metadata
from schedora.academics.policy_models import PolicyDecision, PolicyVersion
from schedora.config import load_settings
from schedora.identity.integration_models import IntegrationAccount
from schedora.identity.models import Account
from schedora.ops_models import RetentionRun

assert Account.metadata is metadata and AcademicChange.metadata is metadata
assert PolicyVersion.metadata is metadata and PolicyDecision.metadata is metadata
assert IntegrationAccount.metadata is metadata
assert RetentionRun.metadata is metadata

connection_url = context.config.attributes.get("database_url")
url = connection_url if isinstance(connection_url, URL) else load_settings().connection_url()

if context.is_offline_mode():
    context.configure(url=url, target_metadata=metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()
else:
    engine = create_engine(url, poolclass=pool.NullPool, connect_args={"connect_timeout": 5})
    try:
        with engine.connect() as connection:
            context.configure(connection=connection, target_metadata=metadata)
            with context.begin_transaction():
                context.run_migrations()
    finally:
        engine.dispose()
