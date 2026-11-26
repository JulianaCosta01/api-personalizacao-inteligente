"""Pontuação do ILS no perfil, sempre com as quatro magnitudes juntas"""

from dataclasses import dataclass, fields

from domain.personalizacao.intensidade import classificar
from domain.shared.exceptions import RegraDeNegocioVioladaError


@dataclass(frozen=True)
class PontuacaoIls:
    estilo_processamento: int
    percepcao: int
    entrada: int
    compreensao: int

    def __post_init__(self) -> None:
        for campo in fields(self):
            magnitude = getattr(self, campo.name)
            # A ausência vale para a pontuação inteira, nunca para uma dimensão só
            if magnitude is None:
                raise RegraDeNegocioVioladaError(
                    code="PONTUACAO_INCOMPLETA",
                    message="A pontuação precisa das quatro dimensões.",
                )
            classificar(magnitude)
