"""First version of the database"""

from pathlib import Path

from alembic import op

revision = "0001"
down_revision = None

SQL = Path(__file__).parents[1] / "sql"


def upgrade():
    cursor = op.get_bind().connection.cursor()
    for name in ("0001_tables", "0002_rules", "0003_access"):
        cursor.execute((SQL / f"{name}.sql").read_text())


def downgrade():
    raise NotImplementedError("Restore a backup instead. History must not be dropped.")
