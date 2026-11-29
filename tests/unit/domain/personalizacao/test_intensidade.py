from dataclasses import FrozenInstanceError
from typing import Any

import pytest

from domain.perfil.dimensoes import Compreensao, Entrada, EstiloProcessamento, Percepcao
from domain.personalizacao.intensidade import (
    MAGNITUDE_MAXIMA,
    MAGNITUDE_MINIMA,
    Intensidade,
    Lado,
    PreferenciaDimensao,
    classificar,
)
from domain.shared.exceptions import RegraDeNegocioVioladaError


@pytest.mark.parametrize(
    ("magnitude", "esperada"),
    [
        (1, Intensidade.EQUILIBRADA),
        (3, Intensidade.EQUILIBRADA),
        (5, Intensidade.MODERADA),
        (7, Intensidade.MODERADA),
        (9, Intensidade.FORTE),
        (11, Intensidade.FORTE),
    ],
)
def test_classifica_todos_os_valores_validos(magnitude: int, esperada: Intensidade) -> None:
    assert classificar(magnitude) is esperada


def test_faixa_vai_de_1_a_11() -> None:
    assert (MAGNITUDE_MINIMA, MAGNITUDE_MAXIMA) == (1, 11)


def test_conjunto_fechado_de_intensidades() -> None:
    assert {i.value for i in Intensidade} == {"equilibrada", "moderada", "forte"}


@pytest.mark.parametrize("magnitude", [2, 4, 6, 8, 10])
def test_rejeita_valores_pares(magnitude: int) -> None:
    with pytest.raises(RegraDeNegocioVioladaError) as erro:
        classificar(magnitude)
    assert erro.value.code == "INTENSIDADE_INVALIDA"


@pytest.mark.parametrize("magnitude", [0, -1, -3, -11, 12, 13, 99])
def test_rejeita_valores_fora_da_faixa(magnitude: int) -> None:
    with pytest.raises(RegraDeNegocioVioladaError) as erro:
        classificar(magnitude)
    assert erro.value.code == "INTENSIDADE_INVALIDA"


@pytest.mark.parametrize("magnitude", [True, False, 5.0, "5", [5]])
def test_rejeita_o_que_nao_e_inteiro(magnitude: Any) -> None:
    with pytest.raises(RegraDeNegocioVioladaError):
        classificar(magnitude)


def test_erro_informa_a_faixa_sem_ecoar_o_valor_recebido() -> None:
    with pytest.raises(RegraDeNegocioVioladaError) as erro:
        classificar(8)
    assert erro.value.details == {"minimo": 1, "maximo": 11}
    assert "8" not in erro.value.message


def test_ausencia_de_intensidade_nao_vira_nenhuma_classe() -> None:
    assert classificar(None) is None


@pytest.mark.parametrize(
    "lado",
    [
        EstiloProcessamento.ATIVO,
        EstiloProcessamento.REFLEXIVO,
        Percepcao.SENSORIAL,
        Percepcao.INTUITIVO,
        Entrada.VISUAL,
        Entrada.VERBAL,
        Compreensao.SEQUENCIAL,
        Compreensao.GLOBAL,
    ],
)
def test_preferencia_aceita_qualquer_lado(lado: Lado) -> None:
    preferencia = PreferenciaDimensao(lado=lado, magnitude=9)
    assert preferencia.lado is lado
    assert preferencia.intensidade is Intensidade.FORTE


def test_preferencia_sem_magnitude_continua_valida() -> None:
    preferencia = PreferenciaDimensao(lado=Entrada.VISUAL)
    assert preferencia.magnitude is None
    assert preferencia.intensidade is None


@pytest.mark.parametrize("magnitude", [4, 0, 13])
def test_preferencia_com_magnitude_invalida_nao_e_criada(magnitude: int) -> None:
    with pytest.raises(RegraDeNegocioVioladaError):
        PreferenciaDimensao(lado=Percepcao.SENSORIAL, magnitude=magnitude)


def test_preferencia_e_imutavel() -> None:
    preferencia = PreferenciaDimensao(lado=Compreensao.GLOBAL, magnitude=5)
    with pytest.raises(FrozenInstanceError):
        preferencia.magnitude = 11  # type: ignore[misc]
