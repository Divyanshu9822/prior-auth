"""Test the connection to the EHR"""

from pathlib import Path

from alembic import op

revision = "0002"
down_revision = "0001"

SQL = Path(__file__).parents[1] / "sql"


def upgrade():
    op.get_bind().connection.cursor().execute((SQL / "0004_ehr_connection.sql").read_text())


def downgrade():
    raise NotImplementedError("Restore a backup instead. History must not be dropped.")
