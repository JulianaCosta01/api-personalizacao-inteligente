from collections.abc import AsyncGenerator, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

import pytest
import pytest_asyncio
from sqlalchemy import and_, delete, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

import infrastructure.database.models  # noqa: F401 -- popula Base.metadata
import infrastructure.queue.models  # noqa: F401 -- popula Base.metadata
from core.config import get_settings
from domain.processamento.status_processamento import StatusProcessamento
from infrastructure.database.base import Base
from infrastructure.database.connection import get_engine
from infrastructure.database.models import (
    AcessoMaterialPersonalizado,
    Aluno,
    LogInteracao,
    MaterialDidatico,
    MaterialPersonalizado,
    PerfilAprendizagem,
    Processamento,
)
from infrastructure.database.session import sessao_transacional
from infrastructure.queue.models import MensagemFila


@pytest_asyncio.fixture(autouse=True)
async def _tabelas() -> None:
    # Estes testes commitam de verdade e não podem depender de outro módulo criar o schema
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


@dataclass
class RegistrosDoTeste:
    """Ids que o teste commitou, apagados no teardown mesmo se o teste falhar"""

    alunos: list[UUID] = field(default_factory=list)
    materiais: list[UUID] = field(default_factory=list)
    perfis: list[UUID] = field(default_factory=list)
    processamentos: list[UUID] = field(default_factory=list)

    def registrar(
        self, aluno_id: UUID, material_id: UUID, perfil_id: UUID, processamento_id: UUID
    ) -> None:
        self.alunos.append(aluno_id)
        self.materiais.append(material_id)
        self.perfis.append(perfil_id)
        self.processamentos.append(processamento_id)


@pytest_asyncio.fixture
async def registros() -> AsyncGenerator[RegistrosDoTeste]:
    registros = RegistrosDoTeste()
    yield registros
    await _apagar(registros)


async def _apagar_ids(session: AsyncSession, modelo: Any, ids: Sequence[UUID]) -> set[UUID]:
    resultado = await session.execute(delete(modelo).where(modelo.id.in_(ids)).returning(modelo.id))
    return set(resultado.scalars().all())


async def _apagar(registros: RegistrosDoTeste) -> None:
    if not registros.alunos:
        return
    alunos, processamentos = registros.alunos, registros.processamentos
    personalizados = select(MaterialPersonalizado.id).where(
        MaterialPersonalizado.processamento_id.in_(processamentos)
    )
    # Ordem das FKs RESTRICT: dependentes primeiro, sempre restritos aos ids do próprio teste
    async with sessao_transacional() as session:
        await session.execute(
            delete(AcessoMaterialPersonalizado).where(
                or_(
                    AcessoMaterialPersonalizado.aluno_id.in_(alunos),
                    AcessoMaterialPersonalizado.material_personalizado_id.in_(personalizados),
                )
            )
        )
        await session.execute(
            delete(MensagemFila).where(MensagemFila.processamento_id.in_(processamentos))
        )
        await session.execute(
            delete(LogInteracao).where(
                or_(
                    LogInteracao.aluno_id.in_(alunos),
                    LogInteracao.processamento_id.in_(processamentos),
                )
            )
        )
        await session.execute(
            delete(MaterialPersonalizado).where(
                MaterialPersonalizado.processamento_id.in_(processamentos)
            )
        )
        apagados = {
            "processamento": (
                await _apagar_ids(session, Processamento, processamentos),
                processamentos,
            ),
            "perfil": (
                await _apagar_ids(session, PerfilAprendizagem, registros.perfis),
                registros.perfis,
            ),
            "material": (
                await _apagar_ids(session, MaterialDidatico, registros.materiais),
                registros.materiais,
            ),
            "aluno": (await _apagar_ids(session, Aluno, alunos), alunos),
        }
    faltando = {
        tabela: set(ids) - feitos for tabela, (feitos, ids) in apagados.items() if set(ids) - feitos
    }
    if faltando:
        raise AssertionError(f"Limpeza do teste não encontrou registros que ele criou: {faltando}")


@pytest_asyncio.fixture
async def fila_sem_residuos() -> None:
    """Falha antes da semeadura se a fila tem trabalho de fora do teste que o Worker pegaria"""
    idade_maxima = timedelta(seconds=get_settings().worker_idade_maxima_presos_segundos)
    async with sessao_transacional() as session:
        residuos = (
            await session.execute(
                select(Processamento.status, Processamento.id).where(
                    or_(
                        and_(
                            Processamento.status == StatusProcessamento.PENDENTE.value,
                            Processamento.id.in_(select(MensagemFila.processamento_id)),
                        ),
                        and_(
                            Processamento.status == StatusProcessamento.EM_PROCESSAMENTO.value,
                            Processamento.inicio < datetime.now(UTC) - idade_maxima,
                        ),
                    )
                )
            )
        ).all()
    if residuos:
        resumo = ", ".join(f"{status} {id_}" for status, id_ in residuos[:5])
        pytest.fail(
            f"Banco de teste contaminado: {len(residuos)} processamento(s) de fora do teste "
            f"seriam reivindicados ou recuperados antes dos dele ({resumo}). "
            "Nada foi apagado; recrie o banco de teste.",
            pytrace=False,
        )
