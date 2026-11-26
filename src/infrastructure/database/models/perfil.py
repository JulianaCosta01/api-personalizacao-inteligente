from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    SmallInteger,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from domain.personalizacao.intensidade import MAGNITUDE_MAXIMA, MAGNITUDE_MINIMA
from infrastructure.database.base import Base

if TYPE_CHECKING:
    from infrastructure.database.models.aluno import Aluno
    from infrastructure.database.models.processamento import Processamento

_COLUNAS_PONTUACAO = tuple(
    f"pontuacao_{d}" for d in ("estilo_processamento", "percepcao", "entrada", "compreensao")
)


def _magnitude_valida(coluna: str) -> CheckConstraint:
    # Espelha a regra de domain.personalizacao.intensidade para gravações fora da API
    return CheckConstraint(
        f"{coluna} IS NULL OR ({coluna} BETWEEN {MAGNITUDE_MINIMA} AND {MAGNITUDE_MAXIMA}"
        f" AND {coluna} % 2 = 1)",
        name=f"{coluna}_valida",
    )


def _pontuacao_completa() -> CheckConstraint:
    nulas = " AND ".join(f"{c} IS NULL" for c in _COLUNAS_PONTUACAO)
    preenchidas = " AND ".join(f"{c} IS NOT NULL" for c in _COLUNAS_PONTUACAO)
    return CheckConstraint(f"({nulas}) OR ({preenchidas})", name="pontuacao_completa")


class PerfilAprendizagem(Base):
    """Resultado do questionário Felder-Silverman.

    Relação 1:N com Aluno: cada aplicação do questionário cria um novo registro,
    preservando o histórico; não há endpoint de atualização.
    """

    __tablename__ = "perfil"
    __table_args__ = (
        Index("ix_perfil_aluno_id", "aluno_id"),
        *(_magnitude_valida(c) for c in _COLUNAS_PONTUACAO),
        _pontuacao_completa(),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    aluno_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("aluno.id", ondelete="RESTRICT", name="fk_perfil_aluno_id"),
        nullable=False,
    )
    # As quatro dimensões do Felder-Silverman: pares curtos (ex. "Ativo"/"Reflexivo",
    # "Sequencial"/"Global"); 20 dá folga sem exigir CHECK (ver nota em Aluno.grupo_experimental).
    estilo_processamento: Mapped[str] = mapped_column(String(20), nullable=False)
    percepcao: Mapped[str] = mapped_column(String(20), nullable=False)
    entrada: Mapped[str] = mapped_column(String(20), nullable=False)
    compreensao: Mapped[str] = mapped_column(String(20), nullable=False)
    # Texto gerado pelo Gemini de forma síncrona; nulo se a chamada falhar ou
    # estourar o tempo-limite, não bloqueia a criação do perfil.
    descricao_llm: Mapped[str | None] = mapped_column(Text, nullable=True)
    data_atualizacao: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    # Magnitudes do ILS, nulas nos perfis sem questionário
    pontuacao_estilo_processamento: Mapped[int | None] = mapped_column(SmallInteger)
    pontuacao_percepcao: Mapped[int | None] = mapped_column(SmallInteger)
    pontuacao_entrada: Mapped[int | None] = mapped_column(SmallInteger)
    pontuacao_compreensao: Mapped[int | None] = mapped_column(SmallInteger)

    aluno: Mapped["Aluno"] = relationship(back_populates="perfis")
    processamentos: Mapped[list["Processamento"]] = relationship(back_populates="perfil")
