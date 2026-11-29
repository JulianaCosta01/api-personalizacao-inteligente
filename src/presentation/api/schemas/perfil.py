from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, StrictInt

from domain.perfil.dimensoes import Compreensao, Entrada, EstiloProcessamento, Percepcao


class PontuacaoIlsSchema(BaseModel):
    # Só o tipo é checado aqui, faixa e paridade ficam com o domínio
    model_config = ConfigDict(extra="forbid", from_attributes=True)

    estilo_processamento: StrictInt
    percepcao: StrictInt
    entrada: StrictInt
    compreensao: StrictInt


class PerfilCadastroRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    estilo_processamento: EstiloProcessamento
    percepcao: Percepcao
    entrada: Entrada
    compreensao: Compreensao
    pontuacao: PontuacaoIlsSchema | None = None


class PerfilResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    aluno_id: UUID
    estilo_processamento: EstiloProcessamento
    percepcao: Percepcao
    entrada: Entrada
    compreensao: Compreensao
    descricao_llm: str | None
    data_atualizacao: datetime
    pontuacao: PontuacaoIlsSchema | None


class PaginacaoResponse(BaseModel):
    page: int
    page_size: int
    total_items: int
    total_pages: int


class PerfilListagemResponse(BaseModel):
    data: list[PerfilResponse]
    pagination: PaginacaoResponse
