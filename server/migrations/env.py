from alembic import context
from sqlalchemy import create_engine, pool, text

OWNER = "prior_auth_owner"
APP_ROLES = ("app_api", "app_worker", "app_reader", "app_retention")


def prepare(connection):
    """Tables belong to a plain role, so functions that run as the owner are not superusers."""
    known = set(connection.execute(text("select rolname from pg_roles")).scalars())
    for role in (OWNER, *APP_ROLES):
        if role not in known:
            connection.execute(text(f"create role {role} nologin"))
    connection.execute(text(f"grant create, usage on schema public to {OWNER}"))
    connection.execute(text(f"set role {OWNER}"))


engine = create_engine(context.config.attributes["url"], poolclass=pool.NullPool)
with engine.begin() as connection:
    prepare(connection)
    context.configure(connection=connection)
    context.run_migrations()
