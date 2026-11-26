"""adiciona a pontuação do ILS ao perfil

Revision ID: e4a9c27d1f60
Revises: c3d8f1a07b52
Create Date: 2026-11-26 14:30:00.000000

Quatro magnitudes opcionais, ímpares de 1 a 11, gravadas juntas ou nenhuma
Perfis já existentes ficam com as quatro nulas, sem pontuação presumida
Downgrade destrutivo: remove as colunas e apaga as pontuações gravadas, faça backup antes
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "e4a9c27d1f60"
down_revision: str | Sequence[str] | None = "c3d8f1a07b52"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_COLUNAS = (
    "pontuacao_estilo_processamento",
    "pontuacao_percepcao",
    "pontuacao_entrada",
    "pontuacao_compreensao",
)


def upgrade() -> None:
    """Upgrade schema."""
    for coluna in _COLUNAS:
        op.add_column("perfil", sa.Column(coluna, sa.SmallInteger(), nullable=True))
        op.create_check_constraint(
            op.f(f"ck_perfil_{coluna}_valida"),
            "perfil",
            f"{coluna} IS NULL OR ({coluna} BETWEEN 1 AND 11 AND {coluna} % 2 = 1)",
        )
    nulas = " AND ".join(f"{c} IS NULL" for c in _COLUNAS)
    preenchidas = " AND ".join(f"{c} IS NOT NULL" for c in _COLUNAS)
    op.create_check_constraint(
        op.f("ck_perfil_pontuacao_completa"), "perfil", f"({nulas}) OR ({preenchidas})"
    )


def downgrade() -> None:
    """Downgrade schema."""
    # Destrutivo: as pontuações já gravadas são apagadas junto com as colunas
    op.drop_constraint(op.f("ck_perfil_pontuacao_completa"), "perfil", type_="check")
    for coluna in reversed(_COLUNAS):
        op.drop_constraint(op.f(f"ck_perfil_{coluna}_valida"), "perfil", type_="check")
        op.drop_column("perfil", coluna)
