"""Intensidade da preferência em cada dimensão, a partir da pontuação do ILS"""

from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from domain.perfil.dimensoes import Compreensao, Entrada, EstiloProcessamento, Percepcao
from domain.shared.exceptions import RegraDeNegocioVioladaError

Lado = EstiloProcessamento | Percepcao | Entrada | Compreensao

MAGNITUDE_MINIMA = 1
MAGNITUDE_MAXIMA = 11


class Intensidade(StrEnum):
    EQUILIBRADA = "equilibrada"
    MODERADA = "moderada"
    FORTE = "forte"


def classificar(magnitude: int | None) -> Intensidade | None:
    """Classifica a magnitude do ILS, ímpar de 1 a 11, ou devolve None se ela não veio"""
    # A falta de pontuação não vira nenhuma intensidade aqui, quem usa decide o que fazer
    if magnitude is None:
        return None
    if not _magnitude_valida(magnitude):
        raise RegraDeNegocioVioladaError(
            code="INTENSIDADE_INVALIDA",
            message="A intensidade deve ser um número ímpar entre 1 e 11.",
            details={"minimo": MAGNITUDE_MINIMA, "maximo": MAGNITUDE_MAXIMA},
        )
    if magnitude <= 3:
        return Intensidade.EQUILIBRADA
    if magnitude <= 7:
        return Intensidade.MODERADA
    return Intensidade.FORTE


def _magnitude_valida(magnitude: Any) -> bool:
    # bool é subclasse de int e não pode passar como 1
    if isinstance(magnitude, bool) or not isinstance(magnitude, int):
        return False
    return MAGNITUDE_MINIMA <= magnitude <= MAGNITUDE_MAXIMA and magnitude % 2 == 1


@dataclass(frozen=True)
class PreferenciaDimensao:
    lado: Lado
    magnitude: int | None = None

    def __post_init__(self) -> None:
        classificar(self.magnitude)

    @property
    def intensidade(self) -> Intensidade | None:
        return classificar(self.magnitude)
