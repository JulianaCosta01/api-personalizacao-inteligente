from dataclasses import FrozenInstanceError
from typing import Any

import pytest

from domain.perfil.pontuacao import PontuacaoIls
from domain.shared.exceptions import RegraDeNegocioVioladaError

_VALIDA = {"estilo_processamento": 7, "percepcao": 3, "entrada": 9, "compreensao": 5}


def test_aceita_as_quatro_magnitudes_validas() -> None:
    pontuacao = PontuacaoIls(**_VALIDA)

    assert pontuacao.estilo_processamento == 7
    assert pontuacao.percepcao == 3
    assert pontuacao.entrada == 9
    assert pontuacao.compreensao == 5


@pytest.mark.parametrize("dimensao", list(_VALIDA))
@pytest.mark.parametrize("magnitude", [2, 10, 0, -7, 13])
def test_rejeita_magnitude_invalida_em_qualquer_dimensao(dimensao: str, magnitude: int) -> None:
    with pytest.raises(RegraDeNegocioVioladaError) as erro:
        PontuacaoIls(**{**_VALIDA, dimensao: magnitude})
    assert erro.value.code == "INTENSIDADE_INVALIDA"


@pytest.mark.parametrize("dimensao", list(_VALIDA))
def test_rejeita_dimensao_sem_magnitude(dimensao: str) -> None:
    valores: dict[str, Any] = {**_VALIDA, dimensao: None}
    with pytest.raises(RegraDeNegocioVioladaError) as erro:
        PontuacaoIls(**valores)
    assert erro.value.code == "PONTUACAO_INCOMPLETA"


@pytest.mark.parametrize("magnitude", [True, 7.0, "7"])
def test_rejeita_o_que_nao_e_inteiro(magnitude: Any) -> None:
    with pytest.raises(RegraDeNegocioVioladaError):
        PontuacaoIls(**{**_VALIDA, "entrada": magnitude})


def test_pontuacao_e_imutavel() -> None:
    pontuacao = PontuacaoIls(**_VALIDA)
    with pytest.raises(FrozenInstanceError):
        pontuacao.entrada = 11  # type: ignore[misc]
