from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from domain.perfil.dimensoes import Compreensao, Entrada, EstiloProcessamento, Percepcao


@dataclass
class ConteudoPersonalizado:
    conteudo_pdf: bytes
    resumo: str


class CategoriaFalhaTransitoria(StrEnum):
    # Valores estáveis porque aparecem nos logs, sem texto do provedor
    TIMEOUT_TOTAL = "timeout_total"
    HTTP_408 = "http_408"
    HTTP_429 = "http_429"
    HTTP_5XX = "http_5xx"
    REDE = "rede"


class FalhaTransitoriaDoProvedorError(Exception):
    """Falha passageira do provedor, sem carregar a mensagem nem o corpo da resposta"""

    def __init__(self, categoria: CategoriaFalhaTransitoria, status_http: int | None = None):
        self.categoria = categoria
        self.status_http = status_http
        super().__init__(f"Falha transitória do provedor de IA ({categoria.value}).")


class ILLMPort(Protocol):
    # Modelo usado nas chamadas, gravado em cada processamento
    @property
    def modelo(self) -> str: ...

    async def gerar_descricao_perfil(
        self,
        estilo_processamento: EstiloProcessamento,
        percepcao: Percepcao,
        entrada: Entrada,
        compreensao: Compreensao,
    ) -> str | None: ...

    async def reescrever_conteudo(
        self,
        conteudo_original: bytes,
        estilo_processamento: EstiloProcessamento,
        percepcao: Percepcao,
        entrada: Entrada,
        compreensao: Compreensao,
    ) -> ConteudoPersonalizado | None: ...
