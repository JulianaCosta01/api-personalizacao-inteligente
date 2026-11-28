import inspect
import json
import random
from collections.abc import Sequence
from dataclasses import fields, replace
from datetime import UTC, datetime
from itertools import product
from typing import Any
from uuid import uuid4

import pytest

from domain.perfil.dimensoes import Compreensao, Entrada, EstiloProcessamento, Percepcao
from domain.perfil.perfil import Perfil
from domain.perfil.pontuacao import PontuacaoIls
from domain.personalizacao.intensidade import Intensidade, classificar
from domain.personalizacao.plano import (
    Alternativa,
    AtendimentoDemanda,
    AtendimentoQuantidade,
    AtribuicaoDemanda,
    CausaConflito,
    Conflito,
    EspecificacaoVisual,
    ModoPlano,
    MotivoAtendimento,
    OpcoesEquivalentes,
    PapelVisual,
    PlanoDePersonalizacao,
    QuantidadeVisuais,
    RequisitoAcompanhamento,
    SituacaoAtendimento,
    _domina,
    _nao_dominadas,
    calcular_quantidade,
    montar_plano,
    montar_visuais,
    plano_legado,
)
from domain.personalizacao.regras import (
    CATALOGO,
    COMBINACOES_VALIDAS,
    STATUS_CATALOGO,
    VERSAO_REGRAS,
    Abrangencia,
    Acompanhamento,
    Atendimento,
    Catalogo,
    Conteudo,
    CriterioVisual,
    DemandaVisual,
    FaixaQuantidade,
    Formato,
    Regra,
    avaliar_atendimento,
    ordem_atendimento,
)

_AGORA = datetime(2026, 11, 26, tzinfo=UTC)
_A, _R = EstiloProcessamento.ATIVO, EstiloProcessamento.REFLEXIVO
_SEN, _INT = Percepcao.SENSORIAL, Percepcao.INTUITIVO
_VIS, _VER = Entrada.VISUAL, Entrada.VERBAL
_SEQ, _GLO = Compreensao.SEQUENCIAL, Compreensao.GLOBAL

_DIAGRAMAS_NEUTROS = ["FLUXOGRAMA_NUMERADO", "LINHA_DO_TEMPO", "MAPA_MENTAL", "MAPA_DE_CONCEITOS"]


def _perfil(
    processamento: EstiloProcessamento,
    percepcao: Percepcao,
    entrada: Entrada,
    compreensao: Compreensao,
    pontuacao: tuple[int, int, int, int] | None = None,
) -> Perfil:
    return Perfil(
        id=uuid4(),
        aluno_id=uuid4(),
        estilo_processamento=processamento,
        percepcao=percepcao,
        entrada=entrada,
        compreensao=compreensao,
        descricao_llm=None,
        data_atualizacao=_AGORA,
        pontuacao=None if pontuacao is None else PontuacaoIls(*pontuacao),
    )


def _esp(
    formatos: list[str],
    conteudo: str,
    atribuidas: list[tuple[str, str]],
    acompanhamento: str = "NENHUM",
    papel: str = "DEMANDA",
) -> dict[str, Any]:
    return {
        "formatos": formatos,
        "conteudo": conteudo,
        "acompanhamento_exigido": acompanhamento,
        "papel": papel,
        "demandas_atribuidas": [{"demanda_id": d, "nivel": n} for d, n in atribuidas],
    }


def _apoio(acompanhamento: str = "NENHUM") -> dict[str, Any]:
    return _esp(["ESQUEMA_DE_APOIO"], "NEUTRO", [], acompanhamento, "APOIO")


def _at(
    demanda_id: str,
    situacao: str,
    resultado: str | None = None,
    melhor: str | None = None,
    pior: str | None = None,
    motivo: str | None = None,
) -> dict[str, Any]:
    return {
        "demanda_id": demanda_id,
        "situacao": situacao,
        "resultado": resultado,
        "melhor": melhor,
        "pior": pior,
        "motivo": motivo,
    }


def _regra(regra_id: str, nivel: str, origem: str) -> dict[str, str]:
    return {"id": regra_id, "nivel": nivel, "status": "PROPOSTA", "origem": origem}


def _quantidade(
    desejada: tuple[int, int],
    limite: int,
    permitida: tuple[int, int],
    restrito: bool,
    deficit: int,
    atendimento: dict[str, Any] | None,
) -> dict[str, Any]:
    return {
        "desejada": {"minimo": desejada[0], "maximo": desejada[1]},
        "limite_operacional": limite,
        "permitida": {"minimo": permitida[0], "maximo": permitida[1]},
        "restrito_pelo_limite": restrito,
        "deficit": deficit,
        "atendimento": atendimento,
    }


_CABECALHO = {
    "versao_regras": "2026.11.0-proposta",
    "status_catalogo": "proposta, sem validação pedagógica",
}

_E1 = {
    **_CABECALHO,
    "modo": "LEGADO",
    "regras": None,
    "quantidade": None,
    "requisitos_acompanhamento": None,
    "visuais": None,
    "vagas_em_conflito": None,
    "conflitos": None,
    "opcoes_equivalentes": None,
    "atendimentos": None,
    "natureza_atendimentos": None,
}

_SEQ_F = "compreensao.sequencial.forte"
_GLO_F = "compreensao.global.forte"
_SEN_F = "percepcao.sensorial.forte"
_INT_M = "percepcao.intuitivo.moderada"
_REF_M = "estilo_processamento.reflexivo.moderada"

_E2 = {
    **_CABECALHO,
    "modo": "PONTUACAO",
    "regras": [
        _regra(_INT_M, "PREFERENCIA", "PROMPT_ATUAL"),
        _regra("entrada.visual.forte", "EXIGENCIA", "TABELA_DA_EQUIPE"),
        _regra(_SEQ_F, "EXIGENCIA", "TABELA_DA_EQUIPE"),
    ],
    "quantidade": _quantidade(
        (3, 5),
        5,
        (3, 5),
        False,
        0,
        {"regra_id": "entrada.visual.forte", "resultado": "INTEGRAL", "motivo": None},
    ),
    "requisitos_acompanhamento": [],
    "visuais": [
        _esp(["FLUXOGRAMA_NUMERADO", "LINHA_DO_TEMPO"], "NEUTRO", [(_SEQ_F, "INTEGRAL")]),
        _esp(["MAPA_DE_CONCEITOS"], "CONCEITUAL", [(_INT_M, "INTEGRAL")]),
        _apoio(),
    ],
    "vagas_em_conflito": 0,
    "conflitos": [],
    "opcoes_equivalentes": [],
    "atendimentos": [
        _at(_INT_M, "DEFINIDO", "INTEGRAL"),
        _at(_SEQ_F, "DEFINIDO", "INTEGRAL"),
    ],
    "natureza_atendimentos": "PLANEJADO",
}

_E3 = {
    **_CABECALHO,
    "modo": "PONTUACAO",
    "regras": [
        _regra(_REF_M, "PREFERENCIA", "PROMPT_ATUAL"),
        _regra(_SEN_F, "EXIGENCIA", "TABELA_DA_EQUIPE"),
        _regra("entrada.verbal.forte", "EXIGENCIA", "TABELA_DA_EQUIPE"),
        _regra(_SEQ_F, "EXIGENCIA", "TABELA_DA_EQUIPE"),
    ],
    "quantidade": _quantidade(
        (0, 1),
        1,
        (0, 1),
        False,
        0,
        {"regra_id": "entrada.verbal.forte", "resultado": "INTEGRAL", "motivo": None},
    ),
    "requisitos_acompanhamento": [
        {
            "demanda_id": _REF_M,
            "acompanhamento": "ANOTACOES_E_PERGUNTA",
            "abrangencia": "ALGUM_VISUAL",
        }
    ],
    "visuais": [],
    "vagas_em_conflito": 1,
    "conflitos": [
        {
            "status": "NAO_RESOLVIDO",
            "criterio": None,
            "causa": "QUANTIDADE_DESEJADA",
            "vagas": 1,
            "demandas": [_SEQ_F, _SEN_F],
            "alternativas": [
                {
                    "especificacoes": [
                        _esp(
                            ["FLUXOGRAMA_NUMERADO", "LINHA_DO_TEMPO"],
                            "CONCRETO",
                            [(_SEQ_F, "INTEGRAL"), (_SEN_F, "PARCIAL")],
                        )
                    ],
                    "resultado": {_SEQ_F: "INTEGRAL", _SEN_F: "PARCIAL"},
                },
                {
                    "especificacoes": [_esp(["FOTO_REAL"], "CONCRETO", [(_SEN_F, "INTEGRAL")])],
                    "resultado": {_SEQ_F: "NENHUM", _SEN_F: "INTEGRAL"},
                },
            ],
        }
    ],
    "opcoes_equivalentes": [],
    "atendimentos": [
        _at(_REF_M, "GARANTIDO_PELAS_ALTERNATIVAS", "INTEGRAL"),
        _at(_SEN_F, "DEPENDE_DO_CONFLITO", None, "INTEGRAL", "PARCIAL", "CONFLITO_NAO_RESOLVIDO"),
        _at(_SEQ_F, "DEPENDE_DO_CONFLITO", None, "INTEGRAL", "NENHUM", "CONFLITO_NAO_RESOLVIDO"),
    ],
    "natureza_atendimentos": "PLANEJADO",
}

_E4 = {
    **_CABECALHO,
    "modo": "PONTUACAO",
    "regras": [
        _regra("entrada.visual.forte", "EXIGENCIA", "TABELA_DA_EQUIPE"),
        _regra(_GLO_F, "EXIGENCIA", "TABELA_DA_EQUIPE"),
    ],
    "quantidade": _quantidade(
        (3, 5),
        1,
        (1, 1),
        True,
        2,
        {
            "regra_id": "entrada.visual.forte",
            "resultado": "PARCIAL",
            "motivo": "LIMITE_OPERACIONAL",
        },
    ),
    "requisitos_acompanhamento": [],
    "visuais": [_esp(["MAPA_MENTAL"], "NEUTRO", [(_GLO_F, "INTEGRAL")])],
    "vagas_em_conflito": 0,
    "conflitos": [],
    "opcoes_equivalentes": [],
    "atendimentos": [_at(_GLO_F, "DEFINIDO", "INTEGRAL")],
    "natureza_atendimentos": "PLANEJADO",
}


def _registro(perfil: Perfil, limite: int, catalogo: Catalogo = CATALOGO) -> dict[str, Any]:
    return montar_plano(perfil, limite, catalogo).para_registro()


def _catalogo_com(**trocas: dict[str, Any]) -> Catalogo:
    regras = tuple(
        replace(r, **trocas[r.id.replace(".", "_")]) if r.id.replace(".", "_") in trocas else r
        for r in CATALOGO.regras
    )
    return replace(CATALOGO, regras=regras)


# Exemplos aprovados


def test_e1_perfil_sem_pontuacao() -> None:
    assert _registro(_perfil(_A, _SEN, _VIS, _GLO), 1) == _E1


def test_e2_demandas_atendidas_com_apoio() -> None:
    assert _registro(_perfil(_A, _INT, _VIS, _SEQ, (1, 5, 9, 11)), 5) == _E2


def test_e3_conflito_localizado_com_limite_atual() -> None:
    assert _registro(_perfil(_R, _SEN, _VER, _SEQ, (7, 11, 9, 9)), 1) == _E3


def test_e4_restricao_pelo_limite() -> None:
    assert _registro(_perfil(_A, _SEN, _VIS, _GLO, (1, 3, 11, 9)), 1) == _E4


@pytest.mark.parametrize("exemplo", [_E1, _E2, _E3, _E4])
def test_exemplos_viram_json_valido(exemplo: dict[str, Any]) -> None:
    assert json.loads(json.dumps(exemplo, ensure_ascii=False)) == exemplo


# Modo legado


def test_legado_tem_todos_os_campos_de_decisao_nulos() -> None:
    plano = montar_plano(_perfil(_A, _SEN, _VIS, _GLO), 5)
    assert plano.modo is ModoPlano.LEGADO
    assert plano == plano_legado()


def test_legado_nao_depende_do_limite() -> None:
    perfil = _perfil(_R, _INT, _VER, _SEQ)
    assert _registro(perfil, 0) == _registro(perfil, 5) == _E1


def test_legado_com_decisao_preenchida_e_recusado() -> None:
    with pytest.raises(ValueError, match="legado"):
        replace(plano_legado(), visuais=())


def test_pontuacao_com_campo_nulo_e_recusada() -> None:
    plano = montar_plano(_perfil(_A, _INT, _VIS, _SEQ, (1, 5, 9, 11)), 5)
    with pytest.raises(ValueError, match="todas as decisões"):
        replace(plano, conflitos=None)


def test_limite_operacional_invalido_e_recusado() -> None:
    for limite in (-1, True, 1.0):
        with pytest.raises(ValueError):
            montar_plano(_perfil(_A, _SEN, _VIS, _GLO, (1, 3, 11, 9)), limite)  # type: ignore[arg-type]


# natureza_atendimentos e ausência de execução (AG5)


def test_ag5_natureza_derivada_do_modo() -> None:
    assert _registro(_perfil(_A, _INT, _VIS, _SEQ, (1, 5, 9, 11)), 5)["natureza_atendimentos"] == (
        "PLANEJADO"
    )
    assert _registro(_perfil(_A, _INT, _VIS, _SEQ), 5)["natureza_atendimentos"] is None


def test_ag5_natureza_nao_e_atributo_do_objeto() -> None:
    nomes = {f.name for f in fields(PlanoDePersonalizacao)}
    assert "natureza_atendimentos" not in nomes
    assert "natureza_atendimentos" not in inspect.signature(PlanoDePersonalizacao).parameters


def test_ag5_registro_tem_so_os_campos_do_objeto_mais_a_natureza() -> None:
    nomes = {f.name for f in fields(PlanoDePersonalizacao)}
    for plano in (montar_plano(_perfil(_R, _SEN, _VER, _SEQ, (7, 11, 9, 9)), 1), plano_legado()):
        assert set(plano.para_registro()) == nomes | {"natureza_atendimentos"}


def test_ag5_plano_nao_recebe_dados_de_execucao() -> None:
    assert list(inspect.signature(montar_plano).parameters) == [
        "perfil",
        "limite_operacional",
        "catalogo",
    ]


# Estrutura fechada: qualquer campo novo, inclusive de execução, quebra estes testes
_CAMPOS_DO_DOMINIO: dict[type, set[str]] = {
    PlanoDePersonalizacao: {
        "versao_regras",
        "status_catalogo",
        "modo",
        "regras",
        "quantidade",
        "requisitos_acompanhamento",
        "visuais",
        "vagas_em_conflito",
        "conflitos",
        "opcoes_equivalentes",
        "atendimentos",
    },
    QuantidadeVisuais: {
        "desejada",
        "limite_operacional",
        "permitida",
        "restrito_pelo_limite",
        "deficit",
        "atendimento",
    },
    AtendimentoQuantidade: {"regra_id", "resultado", "motivo"},
    RequisitoAcompanhamento: {"demanda_id", "acompanhamento", "abrangencia"},
    EspecificacaoVisual: {
        "formatos",
        "conteudo",
        "acompanhamento_exigido",
        "papel",
        "demandas_atribuidas",
    },
    AtribuicaoDemanda: {"demanda_id", "nivel"},
    Alternativa: {"especificacoes", "resultado"},
    Conflito: {"causa", "vagas", "demandas", "alternativas", "status", "criterio"},
    OpcoesEquivalentes: {"vagas", "resultado", "opcoes"},
    AtendimentoDemanda: {"demanda_id", "situacao", "resultado", "melhor", "pior", "motivo"},
}


@pytest.mark.parametrize("classe", list(_CAMPOS_DO_DOMINIO))
def test_ag5_objetos_do_plano_tem_so_os_campos_previstos(classe: type) -> None:
    assert {f.name for f in fields(classe)} == _CAMPOS_DO_DOMINIO[classe]


def _conferir_registro_fechado(registro: dict[str, Any]) -> None:
    assert set(registro) == _CAMPOS_DO_DOMINIO[PlanoDePersonalizacao] | {"natureza_atendimentos"}
    if registro["modo"] == "LEGADO":
        return
    faixa = {"minimo", "maximo"}
    quantidade = registro["quantidade"]
    assert set(quantidade) == _CAMPOS_DO_DOMINIO[QuantidadeVisuais]
    assert set(quantidade["desejada"]) == set(quantidade["permitida"]) == faixa
    if quantidade["atendimento"] is not None:
        assert set(quantidade["atendimento"]) == _CAMPOS_DO_DOMINIO[AtendimentoQuantidade]
    for regra in registro["regras"]:
        assert set(regra) == {"id", "nivel", "status", "origem"}
    for requisito in registro["requisitos_acompanhamento"]:
        assert set(requisito) == _CAMPOS_DO_DOMINIO[RequisitoAcompanhamento]

    def especificacoes(itens: list[dict[str, Any]]) -> None:
        for e in itens:
            assert set(e) == _CAMPOS_DO_DOMINIO[EspecificacaoVisual]
            for a in e["demandas_atribuidas"]:
                assert set(a) == _CAMPOS_DO_DOMINIO[AtribuicaoDemanda]

    especificacoes(registro["visuais"])
    ids = {r["id"] for r in registro["regras"]}
    for conflito in registro["conflitos"]:
        assert set(conflito) == _CAMPOS_DO_DOMINIO[Conflito]
        for alternativa in conflito["alternativas"]:
            assert set(alternativa) == _CAMPOS_DO_DOMINIO[Alternativa]
            assert set(alternativa["resultado"]) <= ids
            especificacoes(alternativa["especificacoes"])
    for grupo in registro["opcoes_equivalentes"]:
        assert set(grupo) == _CAMPOS_DO_DOMINIO[OpcoesEquivalentes]
        assert set(grupo["resultado"]) <= ids
        for opcao in grupo["opcoes"]:
            especificacoes(opcao)
    for atendimento in registro["atendimentos"]:
        assert set(atendimento) == _CAMPOS_DO_DOMINIO[AtendimentoDemanda]


# Quantidade


@pytest.mark.parametrize(
    ("lado", "magnitude", "limite", "permitida", "resultado", "motivo"),
    [
        (_VIS, 11, 0, (0, 0), "NENHUM", "LIMITE_OPERACIONAL"),
        (_VIS, 11, 1, (1, 1), "PARCIAL", "LIMITE_OPERACIONAL"),
        (_VIS, 11, 3, (3, 3), "INTEGRAL", None),
        (_VIS, 11, 5, (3, 5), "INTEGRAL", None),
        (_VIS, 5, 0, (0, 0), "NENHUM", "LIMITE_OPERACIONAL"),
        (_VIS, 5, 1, (1, 1), "PARCIAL", "LIMITE_OPERACIONAL"),
        (_VIS, 5, 3, (2, 3), "INTEGRAL", None),
        (_VER, 5, 0, (0, 0), "NENHUM", "LIMITE_OPERACIONAL"),
        (_VER, 5, 1, (1, 1), "INTEGRAL", None),
        (_VER, 11, 0, (0, 0), "INTEGRAL", None),
        (_VER, 11, 5, (0, 1), "INTEGRAL", None),
    ],
)
def test_quantidade_e_atendimento_da_entrada(
    lado: Entrada,
    magnitude: int,
    limite: int,
    permitida: tuple[int, int],
    resultado: str,
    motivo: str | None,
) -> None:
    registro = _registro(_perfil(_A, _SEN, lado, _GLO, (1, 1, magnitude, 1)), limite)
    quantidade = registro["quantidade"]
    assert (quantidade["permitida"]["minimo"], quantidade["permitida"]["maximo"]) == permitida
    assert quantidade["atendimento"]["resultado"] == resultado
    assert quantidade["atendimento"]["motivo"] == motivo


@pytest.mark.parametrize("limite", [0, 1, 3, 5])
def test_entrada_equilibrada_nao_tem_atendimento(limite: int) -> None:
    registro = _registro(_perfil(_A, _SEN, _VIS, _GLO, (1, 1, 3, 1)), limite)
    assert registro["quantidade"]["atendimento"] is None
    assert registro["quantidade"]["desejada"] == {"minimo": 1, "maximo": 2}


def test_quantidade_calcula_restricao_e_deficit() -> None:
    quantidade = calcular_quantidade(FaixaQuantidade(3, 5), 4, None)
    assert quantidade.permitida == FaixaQuantidade(3, 4)
    assert quantidade.restrito_pelo_limite is True
    assert quantidade.deficit == 0


def test_entrada_nunca_aparece_como_demanda_visual() -> None:
    registro = _registro(_perfil(_R, _SEN, _VER, _SEQ, (7, 11, 9, 9)), 1)
    ids = {a["demanda_id"] for a in registro["atendimentos"]}
    atribuidas = {
        d["demanda_id"]
        for c in registro["conflitos"]
        for alt in c["alternativas"]
        for e in alt["especificacoes"]
        for d in e["demandas_atribuidas"]
    }
    assert not any(i.startswith("entrada.") for i in ids | atribuidas)


def test_regras_textuais_nao_tem_atendimento_no_plano() -> None:
    plano = montar_plano(_perfil(_A, _INT, _VER, _SEQ, (1, 5, 9, 11)), 5)
    assert plano.regras is not None and plano.atendimentos is not None
    com_atendimento = {a.demanda_id for a in plano.atendimentos}
    so_texto = {
        r.id for r in plano.regras if r.demanda_visual is None and r.demanda_acompanhamento is None
    }
    assert so_texto and not (so_texto & com_atendimento)


# Dominância ordinal


def _alt(*resultados: Atendimento) -> Alternativa:
    return Alternativa((), tuple((f"d{i}", r) for i, r in enumerate(resultados)))


_I, _P, _N = Atendimento.INTEGRAL, Atendimento.PARCIAL, Atendimento.NENHUM


def test_domina_quando_e_pelo_menos_igual_em_tudo_e_melhor_em_algo() -> None:
    assert _domina(_alt(_I, _P), _alt(_P, _P))
    assert _domina(_alt(_I, _N), _alt(_P, _N))


def test_nao_domina_em_empate() -> None:
    assert not _domina(_alt(_I, _P), _alt(_I, _P))


def test_nao_domina_quando_ha_troca_entre_demandas() -> None:
    assert not _domina(_alt(_I, _P), _alt(_P, _I))
    assert not _domina(_alt(_P, _I), _alt(_I, _P))


def test_troca_que_so_pesos_resolveriam_continua_sem_dominancia() -> None:
    # Somando pontos, a primeira ganharia de 4 a 3, mas pela escala ordinal não domina
    primeira, segunda = _alt(_I, _I, _N), _alt(_P, _P, _P)
    assert not _domina(primeira, segunda) and not _domina(segunda, primeira)
    assert _nao_dominadas([primeira, segunda]) == [primeira, segunda]


# Atribuições derivadas do catálogo


def test_atribuicoes_iguais_no_visual_se_fundem_numa_alternativa() -> None:
    # Com uma vaga, "Intuitivo integral" e "Intuitivo integral + Global parcial" dão o mesmo visual
    registro = _registro(_perfil(_A, _INT, _VER, _GLO, (1, 11, 11, 9)), 1)
    assert registro["opcoes_equivalentes"] == []
    alternativas = registro["conflitos"][0]["alternativas"]
    especificacoes = [json.dumps(a["especificacoes"], sort_keys=True) for a in alternativas]
    assert len(especificacoes) == len(set(especificacoes)) == 2


def test_atribuicoes_refletem_o_atendimento_do_catalogo() -> None:
    plano = montar_plano(_perfil(_A, _INT, _VER, _GLO, (1, 11, 11, 9)), 1)
    regras = {r.id: r for r in plano.regras or ()}
    for especificacao in plano.todas_as_especificacoes():
        for atribuicao in especificacao.demandas_atribuidas:
            demanda = regras[atribuicao.demanda_id].demanda_visual
            assert demanda is not None
            obtido = avaliar_atendimento(demanda, especificacao.formatos, especificacao.conteudo)
            assert obtido is atribuicao.nivel


# Situações dos atendimentos


def test_atendimento_definido_garantido_e_dependente() -> None:
    plano = montar_plano(_perfil(_R, _SEN, _VER, _SEQ, (7, 11, 9, 9)), 1)
    situacoes = {a.demanda_id: a.situacao for a in plano.atendimentos or ()}
    assert situacoes == {
        _REF_M: SituacaoAtendimento.GARANTIDO_PELAS_ALTERNATIVAS,
        _SEN_F: SituacaoAtendimento.DEPENDE_DO_CONFLITO,
        _SEQ_F: SituacaoAtendimento.DEPENDE_DO_CONFLITO,
    }


def test_conflito_lista_so_as_demandas_com_resultado_variavel() -> None:
    plano = montar_plano(_perfil(_R, _SEN, _VER, _SEQ, (7, 11, 9, 9)), 1)
    conflito = (plano.conflitos or ())[0]
    assert conflito.demandas == (_SEQ_F, _SEN_F)
    assert _REF_M not in conflito.demandas
    assert plano.vagas_em_conflito == conflito.vagas == 1


def test_atendimento_inconsistente_e_recusado() -> None:
    with pytest.raises(ValueError):
        AtendimentoDemanda("x", SituacaoAtendimento.DEFINIDO, Atendimento.PARCIAL)
    with pytest.raises(ValueError):
        AtendimentoDemanda(
            "x",
            SituacaoAtendimento.DEPENDE_DO_CONFLITO,
            melhor=Atendimento.PARCIAL,
            pior=Atendimento.INTEGRAL,
            motivo=MotivoAtendimento.CONFLITO_NAO_RESOLVIDO,
        )
    with pytest.raises(ValueError):
        AtendimentoDemanda(
            "x",
            SituacaoAtendimento.DEFINIDO,
            Atendimento.NENHUM,
            motivo=MotivoAtendimento.CONFLITO_NAO_RESOLVIDO,
        )


# Visuais consensuais e opções equivalentes (catálogos sintéticos)


def _so_parcial_em_dois_formatos() -> DemandaVisual:
    return DemandaVisual(
        integral=(),
        parcial=(
            CriterioVisual(
                frozenset({Formato.FLUXOGRAMA_NUMERADO}), frozenset({Conteudo.CONCRETO})
            ),
            CriterioVisual(frozenset({Formato.MAPA_MENTAL}), frozenset({Conteudo.CONCEITUAL})),
        ),
    )


def test_visual_consensual_e_adotado_e_so_o_residuo_fica_pendente() -> None:
    catalogo = _catalogo_com(
        percepcao_sensorial_forte={"demanda_visual": _so_parcial_em_dois_formatos()},
        compreensao_sequencial_forte={
            "demanda_visual": DemandaVisual(
                integral=(CriterioVisual(frozenset({Formato.LINHA_DO_TEMPO})),)
            )
        },
    )
    plano = montar_plano(_perfil(_A, _SEN, _VIS, _SEQ, (1, 11, 5, 11)), 5, catalogo)
    registro = plano.para_registro()
    assert registro["visuais"] == [_esp(["LINHA_DO_TEMPO"], "NEUTRO", [(_SEQ_F, "INTEGRAL")])]
    assert registro["conflitos"] == []
    assert registro["opcoes_equivalentes"] == [
        {
            "vagas": 1,
            "resultado": {_SEQ_F: "INTEGRAL", _SEN_F: "PARCIAL"},
            "opcoes": [
                [_esp(["FLUXOGRAMA_NUMERADO"], "CONCRETO", [(_SEN_F, "PARCIAL")])],
                [_esp(["MAPA_MENTAL"], "CONCEITUAL", [(_SEN_F, "PARCIAL")])],
            ],
        }
    ]
    assert plano.total_de_vagas() == 2
    atendimentos = {a["demanda_id"]: a for a in registro["atendimentos"]}
    assert atendimentos[_SEQ_F] == _at(_SEQ_F, "DEFINIDO", "INTEGRAL")
    assert atendimentos[_SEN_F] == _at(
        _SEN_F, "GARANTIDO_PELAS_ALTERNATIVAS", "PARCIAL", motivo="SEM_COMBINACAO_COMPATIVEL"
    )


def test_opcoes_equivalentes_sem_visual_consensual() -> None:
    dois_jeitos = DemandaVisual(
        integral=(
            CriterioVisual(
                frozenset({Formato.FLUXOGRAMA_NUMERADO}), frozenset({Conteudo.CONCRETO})
            ),
            CriterioVisual(frozenset({Formato.LINHA_DO_TEMPO}), frozenset({Conteudo.CONCEITUAL})),
        )
    )
    catalogo = _catalogo_com(compreensao_sequencial_forte={"demanda_visual": dois_jeitos})
    plano = montar_plano(_perfil(_A, _SEN, _VIS, _SEQ, (1, 1, 1, 11)), 5, catalogo)
    assert plano.visuais == ()
    assert plano.conflitos == ()
    opcoes = (plano.opcoes_equivalentes or ())[0]
    assert opcoes.vagas == 1 and len(opcoes.opcoes) == 2
    assert plano.atendimentos == (
        AtendimentoDemanda(
            _SEQ_F, SituacaoAtendimento.GARANTIDO_PELAS_ALTERNATIVAS, Atendimento.INTEGRAL
        ),
    )


# Motivos


def test_motivo_limite_operacional_com_limite_zero() -> None:
    registro = _registro(_perfil(_A, _SEN, _VIS, _GLO, (1, 3, 11, 9)), 0)
    assert registro["atendimentos"] == [
        _at(_GLO_F, "DEFINIDO", "NENHUM", motivo="LIMITE_OPERACIONAL")
    ]


def test_composicao_parcial_so_aparece_dentro_de_conflito() -> None:
    # Quem pode ser integral sempre tem uma alternativa não dominada em que sai integral
    sensorial_parcial_na_linha = DemandaVisual(
        integral=(CriterioVisual(frozenset({Formato.FOTO_REAL}), frozenset({Conteudo.CONCRETO})),),
        parcial=(
            CriterioVisual(frozenset({Formato.LINHA_DO_TEMPO}), frozenset({Conteudo.CONCRETO})),
        ),
    )
    catalogo = _catalogo_com(
        percepcao_sensorial_forte={"demanda_visual": sensorial_parcial_na_linha},
        compreensao_sequencial_forte={
            "demanda_visual": DemandaVisual(
                integral=(CriterioVisual(frozenset({Formato.LINHA_DO_TEMPO})),)
            )
        },
    )
    plano = montar_plano(_perfil(_A, _SEN, _VER, _SEQ, (1, 11, 5, 11)), 1, catalogo)
    atendimentos = {a.demanda_id: a for a in plano.atendimentos or ()}
    assert atendimentos[_SEN_F].situacao is SituacaoAtendimento.DEPENDE_DO_CONFLITO
    assert (atendimentos[_SEN_F].melhor, atendimentos[_SEN_F].pior) == (
        Atendimento.INTEGRAL,
        Atendimento.PARCIAL,
    )


def test_motivo_quantidade_desejada_com_faixa_de_maximo_zero() -> None:
    catalogo = _catalogo_com(entrada_verbal_forte={"faixa_quantidade": FaixaQuantidade(0, 0)})
    registro = _registro(_perfil(_A, _SEN, _VER, _GLO, (1, 3, 11, 9)), 5, catalogo)
    assert registro["atendimentos"] == [
        _at(_GLO_F, "DEFINIDO", "NENHUM", motivo="QUANTIDADE_DESEJADA")
    ]
    assert registro["quantidade"]["atendimento"]["resultado"] == "INTEGRAL"


def test_motivo_sem_combinacao_compativel() -> None:
    impossivel = DemandaVisual(
        integral=(CriterioVisual(frozenset({Formato.FOTO_REAL}), frozenset({Conteudo.CONCEITUAL})),)
    )
    catalogo = _catalogo_com(percepcao_sensorial_forte={"demanda_visual": impossivel})
    registro = _registro(_perfil(_A, _SEN, _VIS, _GLO, (1, 11, 5, 9)), 5, catalogo)
    atendimentos = {a["demanda_id"]: a for a in registro["atendimentos"]}
    assert atendimentos[_SEN_F] == _at(
        _SEN_F, "DEFINIDO", "NENHUM", motivo="SEM_COMBINACAO_COMPATIVEL"
    )
    assert atendimentos[_GLO_F]["resultado"] == "INTEGRAL"


def test_causa_do_conflito_pelo_limite_operacional() -> None:
    plano = montar_plano(_perfil(_A, _SEN, _VIS, _SEQ, (1, 11, 5, 11)), 1)
    conflito = (plano.conflitos or ())[0]
    assert conflito.causa.value == "LIMITE_OPERACIONAL"


# Preenchimento do mínimo


def test_apoio_completa_so_o_minimo() -> None:
    plano = montar_plano(_perfil(_A, _INT, _VIS, _SEQ, (1, 5, 9, 11)), 5)
    papeis = [e.papel for e in plano.visuais or ()]
    assert papeis.count(PapelVisual.APOIO) == 1
    assert plano.total_de_vagas() == 3


def test_sem_apoio_quando_o_minimo_e_zero() -> None:
    plano = montar_plano(_perfil(_R, _SEN, _VER, _SEQ, (7, 11, 9, 9)), 1)
    assert not [e for e in plano.visuais or () if e.papel is PapelVisual.APOIO]


def test_vaga_em_conflito_conta_para_o_minimo() -> None:
    # Verbal moderado pede exatamente 1: a vaga em conflito já cumpre o mínimo
    plano = montar_plano(_perfil(_A, _SEN, _VER, _SEQ, (1, 11, 5, 11)), 5)
    assert plano.vagas_em_conflito == 1
    assert plano.visuais == ()


def test_plano_com_apoio_a_mais_e_recusado() -> None:
    plano = montar_plano(_perfil(_A, _INT, _VIS, _SEQ, (1, 5, 9, 11)), 5)
    visuais = plano.visuais or ()
    with pytest.raises(ValueError, match="apoio"):
        replace(plano, visuais=(*visuais[:2], visuais[2], visuais[2]))


# Vaga mínima de acompanhamento (TV1 a TV5; o TV6 é a varredura)


def test_tv1_ativo_forte_sozinho_cria_vaga_minima() -> None:
    registro = _registro(_perfil(_A, _SEN, _VIS, _GLO, (11, 1, 3, 1)), 5)
    assert registro["visuais"] == [_esp(_DIAGRAMAS_NEUTROS, "NEUTRO", [], "TAREFA")]
    assert registro["requisitos_acompanhamento"] == [
        {
            "demanda_id": "estilo_processamento.ativo.forte",
            "acompanhamento": "TAREFA",
            "abrangencia": "TODOS_OS_VISUAIS",
        }
    ]
    assert registro["atendimentos"] == [
        _at("estilo_processamento.ativo.forte", "DEFINIDO", "INTEGRAL")
    ]


def test_tv2_limite_zero_nao_cria_vaga_minima() -> None:
    plano = montar_plano(_perfil(_A, _SEN, _VIS, _GLO, (11, 1, 3, 1)), 0)
    registro = plano.para_registro()
    assert registro["visuais"] == []
    assert registro["vagas_em_conflito"] == 0
    assert len(registro["requisitos_acompanhamento"]) == 1
    assert registro["atendimentos"] == [
        _at("estilo_processamento.ativo.forte", "DEFINIDO", "NENHUM", motivo="LIMITE_OPERACIONAL")
    ]
    assert plano.total_de_vagas() == 0


def test_tv3_reflexivo_forte_com_visual_forte_leva_acompanhamento_ao_apoio() -> None:
    registro = _registro(_perfil(_R, _SEN, _VIS, _GLO, (11, 1, 11, 1)), 5)
    assert registro["visuais"] == [
        _esp(_DIAGRAMAS_NEUTROS, "NEUTRO", [], "ANOTACOES_E_PERGUNTA"),
        _apoio("ANOTACOES_E_PERGUNTA"),
        _apoio("ANOTACOES_E_PERGUNTA"),
    ]
    assert registro["quantidade"]["atendimento"]["resultado"] == "INTEGRAL"


def test_tv4_vaga_minima_com_limite_um_e_visual_forte() -> None:
    registro = _registro(_perfil(_A, _SEN, _VIS, _GLO, (11, 1, 11, 1)), 1)
    assert registro["visuais"] == [_esp(_DIAGRAMAS_NEUTROS, "NEUTRO", [], "TAREFA")]
    assert registro["quantidade"]["deficit"] == 2
    assert registro["quantidade"]["atendimento"] == {
        "regra_id": "entrada.visual.forte",
        "resultado": "PARCIAL",
        "motivo": "LIMITE_OPERACIONAL",
    }


def test_tv5_plano_acima_do_maximo_permitido_e_recusado() -> None:
    plano = montar_plano(_perfil(_A, _SEN, _VER, _GLO, (11, 1, 11, 1)), 5)
    visuais = plano.visuais or ()
    with pytest.raises(ValueError, match="quantidade permitida"):
        replace(plano, visuais=(*visuais, *visuais))


def test_todos_os_visuais_vale_tambem_nas_alternativas_de_conflito() -> None:
    plano = montar_plano(_perfil(_A, _SEN, _VER, _SEQ, (11, 11, 11, 11)), 5)
    assert plano.conflitos
    especificacoes = plano.todas_as_especificacoes()
    assert especificacoes
    assert all(e.acompanhamento_exigido is Acompanhamento.TAREFA for e in especificacoes)


def test_todos_os_visuais_vale_nos_visuais_de_demanda_e_de_apoio() -> None:
    plano = montar_plano(_perfil(_R, _INT, _VIS, _SEQ, (11, 9, 11, 9)), 5)
    papeis = {e.papel for e in plano.visuais or ()}
    assert papeis == {PapelVisual.DEMANDA, PapelVisual.APOIO}
    assert all(
        e.acompanhamento_exigido is Acompanhamento.ANOTACOES_E_PERGUNTA
        for e in plano.todas_as_especificacoes()
    )


def test_acompanhamento_divergente_e_recusado() -> None:
    plano = montar_plano(_perfil(_A, _SEN, _VIS, _GLO, (11, 1, 3, 1)), 5)
    visual = (plano.visuais or ())[0]
    with pytest.raises(ValueError, match="Acompanhamento"):
        replace(plano, visuais=(replace(visual, acompanhamento_exigido=Acompanhamento.NENHUM),))


# Requisito agregado (AG1 a AG4)


def test_ag1_varios_visuais_adotados_com_requisito_agregado() -> None:
    plano = montar_plano(_perfil(_A, _INT, _VIS, _SEQ, (5, 5, 9, 11)), 5)
    registro = plano.para_registro()
    assert registro["requisitos_acompanhamento"] == [
        {
            "demanda_id": "estilo_processamento.ativo.moderada",
            "acompanhamento": "TAREFA",
            "abrangencia": "ALGUM_VISUAL",
        }
    ]
    assert all(e["acompanhamento_exigido"] == "NENHUM" for e in registro["visuais"])
    assert registro["opcoes_equivalentes"] == []
    assert [e for e in plano.visuais or () if e.papel is PapelVisual.DEMANDA][1:]
    assert registro["atendimentos"][0] == _at(
        "estilo_processamento.ativo.moderada", "DEFINIDO", "INTEGRAL"
    )
    ids_atribuidos = {
        d["demanda_id"] for e in registro["visuais"] for d in e["demandas_atribuidas"]
    }
    assert "estilo_processamento.ativo.moderada" not in ids_atribuidos


def test_ag2_requisito_agregado_com_vaga_pendente_fica_garantido() -> None:
    plano = montar_plano(_perfil(_R, _SEN, _VER, _SEQ, (7, 11, 9, 9)), 1)
    atendimento = (plano.atendimentos or ())[0]
    assert atendimento.situacao is SituacaoAtendimento.GARANTIDO_PELAS_ALTERNATIVAS
    assert atendimento.resultado is Atendimento.INTEGRAL
    assert not plano.visuais


def test_ag3_obrigacao_preservada_em_todas_as_alternativas() -> None:
    plano = montar_plano(_perfil(_R, _SEN, _VER, _SEQ, (7, 11, 9, 9)), 1)
    for conflito in plano.conflitos or ():
        for alternativa in conflito.alternativas:
            assert any(e.papel is PapelVisual.DEMANDA for e in alternativa.especificacoes)


@pytest.mark.parametrize(
    ("limite", "esperado"),
    [
        (5, _at("estilo_processamento.ativo.moderada", "DEFINIDO", "INTEGRAL")),
        (
            0,
            _at(
                "estilo_processamento.ativo.moderada",
                "DEFINIDO",
                "NENHUM",
                motivo="LIMITE_OPERACIONAL",
            ),
        ),
    ],
)
def test_ag4_ativo_moderado_sozinho(limite: int, esperado: dict[str, Any]) -> None:
    registro = _registro(_perfil(_A, _SEN, _VIS, _GLO, (5, 1, 3, 1)), limite)
    if limite:
        assert registro["visuais"] == [_esp(_DIAGRAMAS_NEUTROS, "NEUTRO", [])]
    else:
        assert registro["visuais"] == []
    assert registro["atendimentos"] == [esperado]


def test_ag5_atendimento_planejado_nao_e_execucao() -> None:
    plano = montar_plano(_perfil(_R, _SEN, _VER, _SEQ, (7, 11, 9, 9)), 1)
    # Garantido sem nenhum visual adotado: é exigência do plano, não algo já presente
    assert plano.visuais == ()
    assert (plano.atendimentos or ())[0].resultado is Atendimento.INTEGRAL
    assert plano.para_registro()["natureza_atendimentos"] == "PLANEJADO"


# montar_visuais chamado direto


def test_montar_visuais_sem_demandas_nem_requisitos_usa_so_apoio() -> None:
    quantidade = calcular_quantidade(FaixaQuantidade(1, 2), 5, None)
    montagem = montar_visuais((), (), quantidade)
    assert [e.papel for e in montagem.visuais] == [PapelVisual.APOIO]
    assert montagem.atendimentos == {}


# Varredura: 20.736 perfis × limites 0, 1 e 5 = 62.208 cenários

_MAGNITUDES = (1, 3, 5, 7, 9, 11)
_LIMITES = (0, 1, 5)


def _conferir(
    perfil: Perfil, limite: int, plano: PlanoDePersonalizacao, catalogo: Catalogo
) -> None:
    assert plano.modo is ModoPlano.PONTUACAO
    assert perfil.pontuacao is not None
    rotulos = {
        perfil.estilo_processamento,
        perfil.percepcao,
        perfil.entrada,
        perfil.compreensao,
    }
    magnitudes = {
        perfil.estilo_processamento: perfil.pontuacao.estilo_processamento,
        perfil.percepcao: perfil.pontuacao.percepcao,
        perfil.entrada: perfil.pontuacao.entrada,
        perfil.compreensao: perfil.pontuacao.compreensao,
    }
    regras: tuple[Regra, ...] = plano.regras or ()
    for regra in regras:
        assert regra.lado in rotulos
        assert classificar(magnitudes[regra.lado]) is not Intensidade.EQUILIBRADA
    esperadas = len(
        [m for m in magnitudes.values() if classificar(m) is not Intensidade.EQUILIBRADA]
    )
    assert len(regras) == esperadas

    quantidade = plano.quantidade
    assert quantidade is not None
    total = plano.total_de_vagas()
    assert quantidade.permitida.minimo <= total <= quantidade.permitida.maximo
    if limite == 0:
        assert total == 0

    ativas = {r.id for r in regras if r.demanda_visual or r.demanda_acompanhamento}
    atendimentos = plano.atendimentos or ()
    assert {a.demanda_id for a in atendimentos} == ativas
    for atendimento in atendimentos:
        if atendimento.situacao is SituacaoAtendimento.DEPENDE_DO_CONFLITO:
            assert atendimento.motivo is MotivoAtendimento.CONFLITO_NAO_RESOLVIDO
        elif atendimento.resultado is not Atendimento.INTEGRAL:
            assert atendimento.motivo is not None
            # No catálogo real toda demanda pode ser integral, e fora de conflito não sai parcial
            assert atendimento.resultado is not Atendimento.PARCIAL

    for conflito in plano.conflitos or ():
        assert conflito.criterio is None
        assert conflito.demandas
    assert not (plano.conflitos and plano.opcoes_equivalentes)

    especificacoes = plano.todas_as_especificacoes()
    todos = [
        r.demanda_acompanhamento.acompanhamento
        for r in regras
        if r.demanda_acompanhamento
        and r.demanda_acompanhamento.abrangencia is Abrangencia.TODOS_OS_VISUAIS
    ]
    exigido = todos[0] if todos else Acompanhamento.NENHUM
    assert all(e.acompanhamento_exigido is exigido for e in especificacoes)

    visuais = plano.visuais or ()
    for apoio in (e for e in visuais if e.papel is PapelVisual.APOIO):
        assert not apoio.demandas_atribuidas
    minimas = [e for e in visuais if e.papel is PapelVisual.DEMANDA and not e.demandas_atribuidas]
    assert len(minimas) <= 1
    if minimas:
        assert not [r for r in regras if r.demanda_visual]

    # Resultado definido sai só dos visuais de demanda, nunca do apoio
    demandas = {r.id: r.demanda_visual for r in regras if r.demanda_visual}
    de_demanda = [e for e in visuais if e.papel is PapelVisual.DEMANDA]
    for atendimento in atendimentos:
        demanda = demandas.get(atendimento.demanda_id)
        if demanda is None or atendimento.situacao is not SituacaoAtendimento.DEFINIDO:
            continue
        melhor = max(
            (avaliar_atendimento(demanda, e.formatos, e.conteudo) for e in de_demanda),
            key=ordem_atendimento,
            default=Atendimento.NENHUM,
        )
        assert melhor is atendimento.resultado

    garantidos = [
        a
        for a in atendimentos
        if a.situacao is SituacaoAtendimento.GARANTIDO_PELAS_ALTERNATIVAS
        and a.demanda_id not in demandas
    ]
    if garantidos:
        grupos = [a.especificacoes for c in plano.conflitos or () for a in c.alternativas]
        grupos += [o for g in plano.opcoes_equivalentes or () for o in g.opcoes]
        assert grupos
        assert all(any(e.papel is PapelVisual.DEMANDA for e in g) for g in grupos)

    registro = plano.para_registro()
    _conferir_registro_fechado(registro)
    assert registro["natureza_atendimentos"] == "PLANEJADO"
    assert all(r["status"] == "PROPOSTA" for r in registro["regras"])
    assert registro["status_catalogo"] == STATUS_CATALOGO
    assert registro["versao_regras"] == VERSAO_REGRAS
    json.dumps(registro, ensure_ascii=False)


def test_varredura_de_todos_os_perfis_e_limites() -> None:
    cenarios = 0
    for rotulos in product(EstiloProcessamento, Percepcao, Entrada, Compreensao):
        for magnitudes in product(_MAGNITUDES, repeat=4):
            perfil = _perfil(*rotulos, (magnitudes[0], magnitudes[1], magnitudes[2], magnitudes[3]))
            for limite in _LIMITES:
                plano = montar_plano(perfil, limite)
                _conferir(perfil, limite, plano, CATALOGO)
                if cenarios % 97 == 0:
                    assert montar_plano(perfil, limite) == plano
                cenarios += 1
    assert cenarios == 62_208


@pytest.mark.parametrize(
    "plano",
    [
        montar_plano(_perfil(_A, _SEN, _VIS, _GLO), 1),
        montar_plano(_perfil(_A, _INT, _VIS, _SEQ, (1, 5, 9, 11)), 5),
        montar_plano(_perfil(_R, _SEN, _VER, _SEQ, (7, 11, 9, 9)), 1),
        montar_plano(_perfil(_A, _SEN, _VIS, _GLO, (1, 3, 11, 9)), 1),
    ],
    ids=["E1", "E2", "E3", "E4"],
)
def test_ag5_registro_dos_exemplos_e_fechado(plano: PlanoDePersonalizacao) -> None:
    _conferir_registro_fechado(plano.para_registro())


# Regra de k quando nenhuma quantidade atende tudo de forma integral


def _demandas_visuais(plano: PlanoDePersonalizacao) -> int:
    adotadas = sum(1 for e in plano.visuais or () if e.papel is PapelVisual.DEMANDA)
    pendentes = plano.vagas_em_conflito or 0
    return adotadas + pendentes + sum(o.vagas for o in plano.opcoes_equivalentes or ())


def test_k_fica_no_numero_de_demandas_quando_nada_atende_tudo() -> None:
    # Sensorial só pode ser parcial: nenhuma quantidade atende tudo, então k = min(5, 2) = 2
    catalogo = _catalogo_com(
        percepcao_sensorial_forte={"demanda_visual": _so_parcial_em_dois_formatos()}
    )
    plano = montar_plano(_perfil(_A, _SEN, _VIS, _SEQ, (1, 11, 11, 11)), 5, catalogo)
    assert plano.quantidade is not None and plano.quantidade.permitida.maximo == 5
    assert _demandas_visuais(plano) == 2
    assert sum(1 for e in plano.visuais or () if e.papel is PapelVisual.APOIO) == 1


def test_k_fica_no_maximo_quando_ha_mais_demandas_que_vagas() -> None:
    plano = montar_plano(_perfil(_R, _SEN, _VER, _SEQ, (7, 11, 9, 9)), 1)
    assert _demandas_visuais(plano) == 1


def test_k_e_o_menor_numero_que_atende_tudo() -> None:
    plano = montar_plano(_perfil(_A, _INT, _VIS, _SEQ, (1, 5, 9, 11)), 5)
    assert _demandas_visuais(plano) == 2


# Validações negativas dos objetos do domínio


def _especificacao(**trocas: Any) -> EspecificacaoVisual:
    base: dict[str, Any] = {
        "formatos": (Formato.MAPA_MENTAL,),
        "conteudo": Conteudo.NEUTRO,
        "acompanhamento_exigido": Acompanhamento.NENHUM,
        "papel": PapelVisual.DEMANDA,
        "demandas_atribuidas": (AtribuicaoDemanda(_GLO_F, Atendimento.INTEGRAL),),
    }
    return EspecificacaoVisual(**{**base, **trocas})


@pytest.mark.parametrize(
    ("trocas", "mensagem"),
    [
        ({"formatos": ()}, "Formatos"),
        ({"formatos": (Formato.MAPA_MENTAL, Formato.FLUXOGRAMA_NUMERADO)}, "Formatos"),
        ({"formatos": (Formato.MAPA_MENTAL, Formato.MAPA_MENTAL)}, "Formatos"),
        ({"formatos": (Formato.FOTO_REAL,)}, "combinação inválida"),
        (
            {
                "demandas_atribuidas": (
                    AtribuicaoDemanda(_SEQ_F, Atendimento.INTEGRAL),
                    AtribuicaoDemanda(_GLO_F, Atendimento.INTEGRAL),
                )
            },
            "Atribuições",
        ),
        (
            {
                "demandas_atribuidas": (
                    AtribuicaoDemanda(_GLO_F, Atendimento.INTEGRAL),
                    AtribuicaoDemanda(_GLO_F, Atendimento.PARCIAL),
                )
            },
            "Atribuições",
        ),
        ({"papel": PapelVisual.APOIO}, "apoio"),
        (
            {"papel": PapelVisual.APOIO, "formatos": (Formato.ESQUEMA_DE_APOIO,)},
            "apoio",
        ),
        ({"formatos": (Formato.ESQUEMA_DE_APOIO,)}, "esquema de apoio"),
    ],
)
def test_especificacao_invalida_e_recusada(trocas: dict[str, Any], mensagem: str) -> None:
    with pytest.raises(ValueError, match=mensagem):
        _especificacao(**trocas)


def test_atribuicao_sem_atendimento_e_recusada() -> None:
    with pytest.raises(ValueError):
        AtribuicaoDemanda(_GLO_F, Atendimento.NENHUM)


def _alternativa(*especificacoes: EspecificacaoVisual) -> Alternativa:
    return Alternativa(especificacoes, ((_GLO_F, Atendimento.INTEGRAL),))


@pytest.mark.parametrize(
    ("vagas", "alternativas", "demandas", "mensagem"),
    [
        (0, 2, (_GLO_F,), "pelo menos duas"),
        (1, 1, (_GLO_F,), "pelo menos duas"),
        (2, 2, (_GLO_F,), "mesmas vagas"),
        (1, 2, (), "Demandas do conflito"),
        (1, 2, (_SEN_F, _GLO_F), "Demandas do conflito"),
        (1, 2, (_GLO_F, _GLO_F), "Demandas do conflito"),
    ],
)
def test_conflito_invalido_e_recusado(
    vagas: int, alternativas: int, demandas: tuple[str, ...], mensagem: str
) -> None:
    lista = tuple(_alternativa(_especificacao()) for _ in range(alternativas))
    with pytest.raises(ValueError, match=mensagem):
        Conflito(CausaConflito.LIMITE_OPERACIONAL, vagas, demandas, lista)


@pytest.mark.parametrize(
    ("vagas", "opcoes", "mensagem"),
    [
        (0, ((_especificacao(),), (_especificacao(),)), "pelo menos duas"),
        (1, ((_especificacao(),),), "pelo menos duas"),
        (1, ((_especificacao(),), (_especificacao(), _especificacao())), "mesmas vagas"),
    ],
)
def test_opcoes_equivalentes_invalidas_sao_recusadas(
    vagas: int, opcoes: tuple[tuple[EspecificacaoVisual, ...], ...], mensagem: str
) -> None:
    with pytest.raises(ValueError, match=mensagem):
        OpcoesEquivalentes(vagas, ((_GLO_F, Atendimento.INTEGRAL),), opcoes)


@pytest.mark.parametrize(
    "trocas",
    [
        {"permitida": FaixaQuantidade(3, 5)},
        {"restrito_pelo_limite": False},
        {"deficit": 0},
        {"limite_operacional": -1},
    ],
)
def test_quantidade_inconsistente_e_recusada(trocas: dict[str, Any]) -> None:
    valida = calcular_quantidade(FaixaQuantidade(3, 5), 1, None)
    with pytest.raises(ValueError):
        replace(valida, **trocas)


def test_atendimento_de_quantidade_inconsistente_e_recusado() -> None:
    with pytest.raises(ValueError):
        AtendimentoQuantidade(
            "entrada.visual.forte", Atendimento.INTEGRAL, MotivoAtendimento.LIMITE_OPERACIONAL
        )
    with pytest.raises(ValueError):
        AtendimentoQuantidade("entrada.visual.forte", Atendimento.PARCIAL)


def test_plano_com_dois_conflitos_e_recusado() -> None:
    plano = montar_plano(_perfil(_R, _SEN, _VER, _SEQ, (7, 11, 9, 9)), 1)
    conflito = (plano.conflitos or ())[0]
    with pytest.raises(ValueError, match="no máximo um grupo pendente"):
        replace(plano, conflitos=(conflito, conflito), vagas_em_conflito=2)


def test_plano_com_dois_grupos_de_opcoes_equivalentes_e_recusado() -> None:
    plano = montar_plano(_perfil(_A, _SEN, _VIS, _SEQ, (1, 1, 1, 11)), 5, _catalogo_dois_jeitos())
    grupo = (plano.opcoes_equivalentes or ())[0]
    with pytest.raises(ValueError, match="no máximo um grupo pendente"):
        replace(plano, opcoes_equivalentes=(grupo, grupo))


def test_plano_com_conflito_e_opcoes_equivalentes_e_recusado() -> None:
    plano = montar_plano(_perfil(_R, _SEN, _VER, _SEQ, (7, 11, 9, 9)), 1)
    grupo = OpcoesEquivalentes(
        1,
        ((_GLO_F, Atendimento.INTEGRAL),),
        ((_especificacao(),), (_especificacao(formatos=(Formato.MAPA_DE_CONCEITOS,)),)),
    )
    with pytest.raises(ValueError, match="no máximo um grupo pendente"):
        replace(plano, opcoes_equivalentes=(grupo,))


def test_plano_com_vagas_em_conflito_divergentes_e_recusado() -> None:
    plano = montar_plano(_perfil(_R, _SEN, _VER, _SEQ, (7, 11, 9, 9)), 1)
    with pytest.raises(ValueError, match="Vagas em conflito"):
        replace(plano, vagas_em_conflito=0)


def test_plano_com_duas_vagas_minimas_e_recusado() -> None:
    plano = montar_plano(_perfil(_A, _SEN, _VIS, _GLO, (11, 1, 3, 1)), 5)
    vaga = (plano.visuais or ())[0]
    with pytest.raises(ValueError, match="vaga mínima"):
        replace(plano, visuais=(vaga, vaga))


def test_plano_abaixo_do_minimo_permitido_e_recusado() -> None:
    plano = montar_plano(_perfil(_A, _INT, _VIS, _SEQ, (1, 5, 9, 11)), 5)
    with pytest.raises(ValueError, match="quantidade permitida"):
        replace(plano, visuais=(plano.visuais or ())[:2])


def test_plano_legado_com_cada_campo_preenchido_e_recusado() -> None:
    preenchido = montar_plano(_perfil(_A, _INT, _VIS, _SEQ, (1, 5, 9, 11)), 5)
    for campo in (
        "regras",
        "quantidade",
        "requisitos_acompanhamento",
        "visuais",
        "vagas_em_conflito",
        "conflitos",
        "opcoes_equivalentes",
        "atendimentos",
    ):
        with pytest.raises(ValueError, match="legado"):
            replace(plano_legado(), **{campo: getattr(preenchido, campo)})


def test_plano_por_pontuacao_sem_cada_campo_e_recusado() -> None:
    plano = montar_plano(_perfil(_A, _INT, _VIS, _SEQ, (1, 5, 9, 11)), 5)
    for campo in _CAMPOS_DO_DOMINIO[PlanoDePersonalizacao] - {
        "versao_regras",
        "status_catalogo",
        "modo",
    }:
        with pytest.raises(ValueError, match="todas as decisões"):
            replace(plano, **{campo: None})  # type: ignore[arg-type]


def test_atendimentos_da_montagem_sao_somente_leitura() -> None:
    quantidade = calcular_quantidade(FaixaQuantidade(0, 1), 1, None)
    demandas = [(r.id, r.demanda_visual) for r in CATALOGO.regras if r.demanda_visual][:1]
    montagem = montar_visuais(demandas, (), quantidade)
    with pytest.raises(TypeError):
        montagem.atendimentos["outra"] = montagem.atendimentos[demandas[0][0]]  # type: ignore[index]


# Independência da ordem da entrada

_REAIS = [(r.id, r.demanda_visual) for r in CATALOGO.regras if r.demanda_visual is not None]
_PARES_REAIS = [
    [p, c]
    for p in _REAIS
    if p[0].startswith("percepcao")
    for c in _REAIS
    if c[0].startswith("compreensao")
]


@pytest.mark.parametrize("maximo", range(6))
def test_ordem_das_demandas_nao_muda_a_montagem(maximo: int) -> None:
    quantidade = calcular_quantidade(FaixaQuantidade(0, maximo), maximo, None)
    requisito = (
        RequisitoAcompanhamento(
            _REF_M, Acompanhamento.ANOTACOES_E_PERGUNTA, Abrangencia.ALGUM_VISUAL
        ),
    )
    for par in _PARES_REAIS:
        direta = montar_visuais(par, requisito, quantidade)
        invertida = montar_visuais(list(reversed(par)), requisito, quantidade)
        assert direta == invertida


def test_ordem_das_demandas_sinteticas_nao_muda_a_montagem() -> None:
    from itertools import permutations

    for demandas in _CONFIGURACOES_SINTETICAS[:40]:
        quantidade = calcular_quantidade(FaixaQuantidade(0, 3), 3, None)
        esperada = montar_visuais(demandas, (), quantidade)
        for ordem in permutations(demandas):
            assert montar_visuais(list(ordem), (), quantidade) == esperada


def test_ordem_das_regras_no_catalogo_nao_muda_o_plano() -> None:
    invertido = replace(CATALOGO, regras=tuple(reversed(CATALOGO.regras)))
    for indice, rotulos in enumerate(product(EstiloProcessamento, Percepcao, Entrada, Compreensao)):
        for magnitudes in ((1, 5, 9, 11), (11, 9, 5, 3), (7, 7, 1, 9)):
            perfil = _perfil(*rotulos, magnitudes)
            limite = indice % 4
            assert _registro(perfil, limite, invertido) == _registro(perfil, limite)


# Oráculo independente: visuais concretos e dominância por inclusão de fatos

_NIVEL = {Atendimento.NENHUM: 0, Atendimento.PARCIAL: 1, Atendimento.INTEGRAL: 2}
_PARES_CONCRETOS = [
    (f, c)
    for f in Formato
    if f is not Formato.ESQUEMA_DE_APOIO
    for c in Conteudo
    if c in COMBINACOES_VALIDAS[f]
]


def _vetor_concreto(
    demandas: list[tuple[str, DemandaVisual]], visuais: tuple[tuple[Formato, Conteudo], ...]
) -> tuple[tuple[str, int], ...]:
    return tuple(
        sorted(
            (i, max((_NIVEL[d.avaliar(f, c)] for f, c in visuais), default=0)) for i, d in demandas
        )
    )


def _fronteira_por_inclusao(
    vetores: set[tuple[tuple[str, int], ...]],
) -> set[tuple[tuple[str, int], ...]]:
    # Um vetor vira o conjunto de fatos "demanda d chegou ao nível t"; dominar é conter estritamente
    fatos = {v: frozenset((d, t) for d, n in v for t in range(1, n + 1)) for v in vetores}
    return {v for v in vetores if not any(fatos[v] < fatos[w] for w in vetores)}


def _oraculo(
    demandas: list[tuple[str, DemandaVisual]], maximo: int
) -> tuple[int, set[tuple[tuple[str, int], ...]] | None]:
    from itertools import combinations_with_replacement

    uteis = [
        d
        for d in demandas
        if any(d[1].avaliar(f, c) is not Atendimento.NENHUM for f, c in _PARES_CONCRETOS)
    ]
    if not uteis or maximo == 0:
        return 0, None
    for n in range(1, maximo + 1):
        vetores = {
            _vetor_concreto(uteis, m) for m in combinations_with_replacement(_PARES_CONCRETOS, n)
        }
        if any(all(x == 2 for _, x in v) for v in vetores):
            return n, _fronteira_por_inclusao(vetores)
    n = min(maximo, len(uteis))
    vetores = {
        _vetor_concreto(uteis, m) for m in combinations_with_replacement(_PARES_CONCRETOS, n)
    }
    return n, _fronteira_por_inclusao(vetores)


def _vetor_das_especificacoes(
    demandas: list[tuple[str, DemandaVisual]], especificacoes: Sequence[EspecificacaoVisual]
) -> tuple[tuple[str, int], ...]:
    # Avaliação feita aqui mesmo: o pior formato aceito de cada visual de demanda, o melhor visual
    de_demanda = [e for e in especificacoes if e.papel is PapelVisual.DEMANDA]
    return tuple(
        sorted(
            (
                i,
                max(
                    (min(_NIVEL[d.avaliar(f, e.conteudo)] for f in e.formatos) for e in de_demanda),
                    default=0,
                ),
            )
            for i, d in demandas
        )
    )


def _fronteira_da_implementacao(
    demandas: list[tuple[str, DemandaVisual]], maximo: int
) -> tuple[int, set[tuple[tuple[str, int], ...]] | None]:
    """Fronteira lida só dos visuais que a implementação montou, sem os atendimentos dela"""
    quantidade = calcular_quantidade(FaixaQuantidade(0, maximo), maximo, None)
    montagem = montar_visuais(demandas, (), quantidade)
    adotados = [e for e in montagem.visuais if e.papel is PapelVisual.DEMANDA]
    k = (
        len(adotados)
        + montagem.vagas_em_conflito
        + sum(o.vagas for o in montagem.opcoes_equivalentes)
    )
    if k == 0:
        return 0, None
    atribuiveis = [
        (i, d)
        for i, d in demandas
        if any(d.avaliar(f, c) is not Atendimento.NENHUM for f, c in _PARES_CONCRETOS)
    ]
    cenarios = [list(a.especificacoes) for c in montagem.conflitos for a in c.alternativas]
    cenarios += [list(o) for g in montagem.opcoes_equivalentes for o in g.opcoes]
    if not cenarios:
        cenarios = [[]]
    return k, {_vetor_das_especificacoes(atribuiveis, [*adotados, *c]) for c in cenarios}


@pytest.mark.parametrize("maximo", range(6))
def test_oraculo_confere_k_e_fronteira_no_catalogo_real(maximo: int) -> None:
    casos = [[d] for d in _REAIS] + _PARES_REAIS
    for demandas in casos:
        assert _fronteira_da_implementacao(demandas, maximo) == _oraculo(demandas, maximo), [
            d[0] for d in demandas
        ]


def test_oraculo_confere_k_e_fronteira_em_demandas_sinteticas() -> None:
    for indice, demandas in enumerate(_CONFIGURACOES_SINTETICAS):
        maximo = 1 + indice % 3
        assert _fronteira_da_implementacao(demandas, maximo) == _oraculo(demandas, maximo), indice


# Limites 2, 3 e 4, fora da varredura principal


def test_varredura_com_limites_dois_tres_e_quatro() -> None:
    cenarios = 0
    for rotulos in product(EstiloProcessamento, Percepcao, Entrada, Compreensao):
        for m in product(_MAGNITUDES, repeat=4):
            perfil = _perfil(*rotulos, (m[0], m[1], m[2], m[3]))
            for limite in (2, 3, 4):
                _conferir(perfil, limite, montar_plano(perfil, limite), CATALOGO)
                cenarios += 1
    assert cenarios == 62_208


def _catalogo_dois_jeitos() -> Catalogo:
    dois_jeitos = DemandaVisual(
        integral=(
            CriterioVisual(
                frozenset({Formato.FLUXOGRAMA_NUMERADO}), frozenset({Conteudo.CONCRETO})
            ),
            CriterioVisual(frozenset({Formato.LINHA_DO_TEMPO}), frozenset({Conteudo.CONCEITUAL})),
        )
    )
    return _catalogo_com(compreensao_sequencial_forte={"demanda_visual": dois_jeitos})


def _gerar_configuracoes(quantidade: int, semente: int) -> list[list[tuple[str, DemandaVisual]]]:
    # Semente fixa: as mesmas configurações sintéticas em toda execução
    sorteio = random.Random(semente)
    formatos = [f for f in Formato if f is not Formato.ESQUEMA_DE_APOIO]

    def criterio() -> CriterioVisual:
        escolhidos = frozenset(sorteio.sample(formatos, sorteio.randint(1, 3)))
        conteudos = sorteio.choice([None, frozenset({sorteio.choice(list(Conteudo))})])
        return CriterioVisual(escolhidos, conteudos)

    configuracoes: list[list[tuple[str, DemandaVisual]]] = []
    while len(configuracoes) < quantidade:
        demandas = []
        for indice in range(sorteio.randint(2, 4)):
            integral = (criterio(),) if sorteio.random() < 0.85 else ()
            parcial = (criterio(),) if sorteio.random() < 0.7 else ()
            if integral or parcial:
                demandas.append((f"d{indice}", DemandaVisual(integral, parcial)))
        if len(demandas) >= 2:
            configuracoes.append(demandas)
    return configuracoes


_CONFIGURACOES_SINTETICAS = _gerar_configuracoes(200, semente=5)


# Coleções recebidas na construção viram tuplas e não mudam o objeto depois


def test_especificacao_nao_muda_quando_a_lista_original_muda() -> None:
    formatos = [Formato.FLUXOGRAMA_NUMERADO, Formato.LINHA_DO_TEMPO]
    atribuidas = [AtribuicaoDemanda(_SEQ_F, Atendimento.INTEGRAL)]
    especificacao = EspecificacaoVisual(
        formatos,  # type: ignore[arg-type]
        Conteudo.NEUTRO,
        Acompanhamento.NENHUM,
        PapelVisual.DEMANDA,
        atribuidas,  # type: ignore[arg-type]
    )
    formatos.append(Formato.MAPA_MENTAL)
    atribuidas.append(AtribuicaoDemanda("zzz", Atendimento.PARCIAL))
    assert especificacao.formatos == (Formato.FLUXOGRAMA_NUMERADO, Formato.LINHA_DO_TEMPO)
    assert especificacao.demandas_atribuidas == (AtribuicaoDemanda(_SEQ_F, Atendimento.INTEGRAL),)
    hash(especificacao)


def test_especificacao_continua_validando_depois_de_normalizar() -> None:
    with pytest.raises(ValueError, match="Formatos"):
        EspecificacaoVisual(
            [Formato.LINHA_DO_TEMPO, Formato.FLUXOGRAMA_NUMERADO],  # type: ignore[arg-type]
            Conteudo.NEUTRO,
            Acompanhamento.NENHUM,
            PapelVisual.DEMANDA,
            (),
        )


def test_alternativa_nao_muda_quando_as_listas_originais_mudam() -> None:
    especificacoes = [_especificacao()]
    resultado = [[_GLO_F, Atendimento.INTEGRAL]]
    alternativa = Alternativa(especificacoes, resultado)  # type: ignore[arg-type]
    especificacoes.append(_especificacao())
    resultado[0][1] = Atendimento.NENHUM
    resultado.append(["outra", Atendimento.PARCIAL])
    assert alternativa.especificacoes == (_especificacao(),)
    assert alternativa.resultado == ((_GLO_F, Atendimento.INTEGRAL),)
    hash(alternativa)


def test_conflito_nao_muda_quando_as_listas_originais_mudam() -> None:
    plano = montar_plano(_perfil(_R, _SEN, _VER, _SEQ, (7, 11, 9, 9)), 1)
    original = (plano.conflitos or ())[0]
    demandas = list(original.demandas)
    alternativas = list(original.alternativas)
    conflito = Conflito(original.causa, original.vagas, demandas, alternativas)  # type: ignore[arg-type]
    demandas.append("zzz")
    alternativas.pop()
    assert conflito == original


def test_opcoes_equivalentes_nao_mudam_quando_as_listas_originais_mudam() -> None:
    opcao = [_especificacao()]
    outra = _especificacao(formatos=(Formato.MAPA_DE_CONCEITOS,))
    opcoes = [opcao, [outra]]
    grupo = OpcoesEquivalentes(1, [(_GLO_F, Atendimento.INTEGRAL)], opcoes)  # type: ignore[arg-type]
    opcao.append(_especificacao())
    opcoes.pop()
    assert grupo.opcoes == ((_especificacao(),), (outra,))
    assert grupo.resultado == ((_GLO_F, Atendimento.INTEGRAL),)


def test_plano_nao_muda_quando_a_lista_de_visuais_muda() -> None:
    # Mutar a lista depois da construção não pode levar o total além do máximo
    plano = montar_plano(_perfil(_A, _INT, _VIS, _SEQ, (1, 5, 9, 11)), 5)
    visuais = list(plano.visuais or ())
    copia = replace(plano, visuais=visuais)  # type: ignore[arg-type]
    visuais.extend(visuais * 3)
    assert isinstance(copia.visuais, tuple)
    assert copia.total_de_vagas() == 3
    assert copia == plano


def test_plano_com_lista_acima_do_maximo_continua_recusado() -> None:
    plano = montar_plano(_perfil(_A, _INT, _VIS, _SEQ, (1, 5, 9, 11)), 5)
    with pytest.raises(ValueError, match="quantidade permitida"):
        replace(plano, visuais=list(plano.visuais or ()) * 2)  # type: ignore[arg-type]


def test_montagem_normaliza_as_colecoes() -> None:
    quantidade = calcular_quantidade(FaixaQuantidade(0, 1), 1, None)
    montagem = montar_visuais(_PARES_REAIS[0], (), quantidade)
    for campo in ("visuais", "conflitos", "opcoes_equivalentes"):
        assert isinstance(getattr(montagem, campo), tuple)


# Coerência do plano construído fora de montar_plano

_E2_PLANO = montar_plano(_perfil(_A, _INT, _VIS, _SEQ, (1, 5, 9, 11)), 5)
_E3_PLANO = montar_plano(_perfil(_R, _SEN, _VER, _SEQ, (7, 11, 9, 9)), 1)


def test_quantidade_com_limite_zero_e_entrada_integral_e_recusada() -> None:
    quantidade = calcular_quantidade(FaixaQuantidade(3, 5), 0, None)
    with pytest.raises(ValueError, match="Atendimento da Entrada"):
        replace(
            quantidade,
            atendimento=AtendimentoQuantidade("entrada.visual.forte", Atendimento.INTEGRAL),
        )


def test_quantidade_com_motivo_ou_resultado_errado_e_recusada() -> None:
    quantidade = calcular_quantidade(FaixaQuantidade(3, 5), 1, None)
    with pytest.raises(ValueError, match="Atendimento da Entrada"):
        replace(
            quantidade,
            atendimento=AtendimentoQuantidade(
                "entrada.visual.forte", Atendimento.NENHUM, MotivoAtendimento.LIMITE_OPERACIONAL
            ),
        )


def test_plano_sem_atendimentos_e_recusado() -> None:
    with pytest.raises(ValueError, match="Toda demanda ativa"):
        replace(_E2_PLANO, atendimentos=())


def test_plano_com_atendimentos_fora_de_ordem_e_recusado() -> None:
    atendimentos = _E2_PLANO.atendimentos or ()
    with pytest.raises(ValueError, match="Toda demanda ativa"):
        replace(_E2_PLANO, atendimentos=tuple(reversed(atendimentos)))


def test_garantia_sem_vaga_pendente_e_recusada() -> None:
    atendimentos = _E2_PLANO.atendimentos or ()
    garantido = AtendimentoDemanda(
        atendimentos[0].demanda_id,
        SituacaoAtendimento.GARANTIDO_PELAS_ALTERNATIVAS,
        Atendimento.INTEGRAL,
    )
    with pytest.raises(ValueError, match="Garantia sem vaga pendente"):
        replace(_E2_PLANO, atendimentos=(garantido, atendimentos[1]))


def test_dependencia_de_conflito_sem_conflito_e_recusada() -> None:
    atendimentos = _E2_PLANO.atendimentos or ()
    dependente = AtendimentoDemanda(
        atendimentos[0].demanda_id,
        SituacaoAtendimento.DEPENDE_DO_CONFLITO,
        melhor=Atendimento.INTEGRAL,
        pior=Atendimento.PARCIAL,
        motivo=MotivoAtendimento.CONFLITO_NAO_RESOLVIDO,
    )
    with pytest.raises(ValueError, match="Só demanda do conflito"):
        replace(_E2_PLANO, atendimentos=(dependente, atendimentos[1]))


def test_demanda_do_conflito_sem_dependencia_e_recusada() -> None:
    reflexivo, _, sequencial = _E3_PLANO.atendimentos or ()
    definido = AtendimentoDemanda(_SEN_F, SituacaoAtendimento.DEFINIDO, Atendimento.INTEGRAL)
    with pytest.raises(ValueError, match="Só demanda do conflito"):
        replace(_E3_PLANO, atendimentos=(reflexivo, definido, sequencial))


def test_melhor_e_pior_divergentes_das_alternativas_sao_recusados() -> None:
    reflexivo, _, sequencial = _E3_PLANO.atendimentos or ()
    errado = AtendimentoDemanda(
        _SEN_F,
        SituacaoAtendimento.DEPENDE_DO_CONFLITO,
        melhor=Atendimento.INTEGRAL,
        pior=Atendimento.NENHUM,
        motivo=MotivoAtendimento.CONFLITO_NAO_RESOLVIDO,
    )
    with pytest.raises(ValueError, match="Melhor e pior"):
        replace(_E3_PLANO, atendimentos=(reflexivo, errado, sequencial))


def test_resultado_definido_divergente_dos_visuais_e_recusado() -> None:
    _, sequencial = _E2_PLANO.atendimentos or ()
    errado = AtendimentoDemanda(
        _INT_M,
        SituacaoAtendimento.DEFINIDO,
        Atendimento.PARCIAL,
        motivo=MotivoAtendimento.COMPOSICAO_PARCIAL,
    )
    with pytest.raises(ValueError, match="Resultado definido"):
        replace(_E2_PLANO, atendimentos=(errado, sequencial))


def test_garantia_divergente_dos_cenarios_e_recusada() -> None:
    catalogo = _catalogo_com(
        percepcao_sensorial_forte={"demanda_visual": _so_parcial_em_dois_formatos()},
        compreensao_sequencial_forte={
            "demanda_visual": DemandaVisual(
                integral=(CriterioVisual(frozenset({Formato.LINHA_DO_TEMPO})),)
            )
        },
    )
    plano = montar_plano(_perfil(_A, _SEN, _VIS, _SEQ, (1, 11, 5, 11)), 5, catalogo)
    sensorial, sequencial = plano.atendimentos or ()
    assert sensorial.situacao is SituacaoAtendimento.GARANTIDO_PELAS_ALTERNATIVAS
    errado = AtendimentoDemanda(
        _SEN_F, SituacaoAtendimento.GARANTIDO_PELAS_ALTERNATIVAS, Atendimento.INTEGRAL
    )
    with pytest.raises(ValueError, match="Garantia diverge"):
        replace(plano, atendimentos=(errado, sequencial))


def test_acompanhamento_garantido_registrado_como_definido_e_recusado() -> None:
    _, sensorial, sequencial = _E3_PLANO.atendimentos or ()
    definido = AtendimentoDemanda(_REF_M, SituacaoAtendimento.DEFINIDO, Atendimento.INTEGRAL)
    with pytest.raises(ValueError, match="acompanhamento incoerente"):
        replace(_E3_PLANO, atendimentos=(definido, sensorial, sequencial))


def test_resultado_de_cenario_divergente_do_catalogo_e_recusado() -> None:
    conflito = (_E3_PLANO.conflitos or ())[0]
    primeira, segunda = conflito.alternativas
    adulterada = Alternativa(
        primeira.especificacoes, ((_SEQ_F, Atendimento.INTEGRAL), (_SEN_F, Atendimento.NENHUM))
    )
    with pytest.raises(ValueError, match="Resultado de cenário"):
        replace(_E3_PLANO, conflitos=(replace(conflito, alternativas=(adulterada, segunda)),))


def test_atribuicao_divergente_do_catalogo_e_recusada() -> None:
    visuais = _E2_PLANO.visuais or ()
    errada = replace(
        visuais[0], demandas_atribuidas=(AtribuicaoDemanda(_SEQ_F, Atendimento.PARCIAL),)
    )
    with pytest.raises(ValueError, match="Atribuições divergem"):
        replace(_E2_PLANO, visuais=(errada, *visuais[1:]))


def test_quantidade_desejada_divergente_da_regra_de_entrada_e_recusada() -> None:
    regra_entrada = next(r for r in _E2_PLANO.regras or () if r.faixa_quantidade)
    # Mesmo mínimo, para só a divergência com a regra de Entrada ficar em jogo
    outra = calcular_quantidade(FaixaQuantidade(3, 4), 5, regra_entrada)
    with pytest.raises(ValueError, match="regra de Entrada"):
        replace(_E2_PLANO, quantidade=outra)


def test_atendimento_de_quantidade_sem_regra_de_entrada_e_recusado() -> None:
    plano = montar_plano(_perfil(_A, _SEN, _VIS, _GLO, (1, 3, 3, 9)), 5)
    assert plano.quantidade is not None and plano.quantidade.atendimento is None
    regra_visual = CATALOGO.regra_para(_VIS, Intensidade.FORTE)
    falsa = calcular_quantidade(plano.quantidade.desejada, 5, regra_visual)
    with pytest.raises(ValueError, match="Sem regra de Entrada"):
        replace(plano, quantidade=falsa)


def test_requisitos_divergentes_das_regras_sao_recusados() -> None:
    with pytest.raises(ValueError, match="Requisitos de acompanhamento"):
        replace(_E3_PLANO, requisitos_acompanhamento=())


def test_causa_do_conflito_divergente_e_recusada() -> None:
    conflito = (_E3_PLANO.conflitos or ())[0]
    with pytest.raises(ValueError, match="Causa do conflito"):
        replace(_E3_PLANO, conflitos=(replace(conflito, causa=CausaConflito.LIMITE_OPERACIONAL),))


def test_vaga_minima_junto_com_demanda_visual_e_recusada() -> None:
    plano = montar_plano(_perfil(_A, _SEN, _VIS, _GLO, (11, 1, 3, 1)), 5)
    global_forte = CATALOGO.regra_para(_GLO, Intensidade.FORTE)
    assert global_forte is not None
    with pytest.raises(ValueError, match="Vaga mínima"):
        replace(plano, regras=(*(plano.regras or ()), global_forte))


# Demanda sem combinação compatível continua sendo demanda


def test_demanda_sem_combinacao_nao_abre_vaga_minima() -> None:
    impossivel = DemandaVisual(
        integral=(CriterioVisual(frozenset({Formato.FOTO_REAL}), frozenset({Conteudo.CONCEITUAL})),)
    )
    catalogo = _catalogo_com(percepcao_sensorial_forte={"demanda_visual": impossivel})
    plano = montar_plano(_perfil(_A, _SEN, _VIS, _GLO, (11, 11, 3, 1)), 5, catalogo)
    registro = plano.para_registro()
    assert not [e for e in plano.visuais or () if e.papel is PapelVisual.DEMANDA]
    assert registro["visuais"] == [_apoio("TAREFA")]
    assert registro["atendimentos"] == [
        _at(
            "estilo_processamento.ativo.forte",
            "DEFINIDO",
            "NENHUM",
            motivo="SEM_COMBINACAO_COMPATIVEL",
        ),
        _at(_SEN_F, "DEFINIDO", "NENHUM", motivo="SEM_COMBINACAO_COMPATIVEL"),
    ]


def test_sem_demanda_visual_a_vaga_minima_continua_sendo_criada() -> None:
    plano = montar_plano(_perfil(_A, _SEN, _VIS, _GLO, (11, 1, 3, 1)), 5)
    assert [(e.papel, e.demandas_atribuidas) for e in plano.visuais or ()] == [
        (PapelVisual.DEMANDA, ())
    ]


# Ids de demanda repetidos


def test_montar_visuais_recusa_ids_repetidos() -> None:
    quantidade = calcular_quantidade(FaixaQuantidade(0, 2), 2, None)
    demanda = _REAIS[0]
    with pytest.raises(ValueError, match="ids distintos"):
        montar_visuais([demanda, (demanda[0], _REAIS[1][1])], (), quantidade)


# Coerência entre atendimentos definidos e cenários pendentes


def test_demanda_variavel_tirada_do_conflito_e_recusada() -> None:
    conflito = (_E3_PLANO.conflitos or ())[0]
    reflexivo, _, sequencial = _E3_PLANO.atendimentos or ()
    escondida = AtendimentoDemanda(
        _SEN_F,
        SituacaoAtendimento.DEFINIDO,
        Atendimento.NENHUM,
        motivo=MotivoAtendimento.SEM_COMBINACAO_COMPATIVEL,
    )
    with pytest.raises(ValueError, match="exatamente as que variam"):
        replace(
            _E3_PLANO,
            conflitos=(replace(conflito, demandas=(_SEQ_F,)),),
            atendimentos=(reflexivo, escondida, sequencial),
        )


def test_plano_recusa_demanda_variavel_fora_do_conflito_mesmo_sem_a_checagem_do_conflito() -> None:
    # Força o objeto sem passar pelo construtor para exercitar a checagem do próprio plano
    conflito = (_E3_PLANO.conflitos or ())[0]
    adulterado = replace(conflito)
    object.__setattr__(adulterado, "demandas", (_SEQ_F,))
    reflexivo, _, sequencial = _E3_PLANO.atendimentos or ()
    escondida = AtendimentoDemanda(
        _SEN_F,
        SituacaoAtendimento.DEFINIDO,
        Atendimento.NENHUM,
        motivo=MotivoAtendimento.SEM_COMBINACAO_COMPATIVEL,
    )
    with pytest.raises(ValueError, match="precisa estar no conflito"):
        replace(_E3_PLANO, conflitos=(adulterado,), atendimentos=(reflexivo, escondida, sequencial))


def test_garantia_rebaixada_para_definido_e_recusada() -> None:
    catalogo = _catalogo_com(
        percepcao_sensorial_forte={"demanda_visual": _so_parcial_em_dois_formatos()},
        compreensao_sequencial_forte={
            "demanda_visual": DemandaVisual(
                integral=(CriterioVisual(frozenset({Formato.LINHA_DO_TEMPO})),)
            )
        },
    )
    plano = montar_plano(_perfil(_A, _SEN, _VIS, _SEQ, (1, 11, 5, 11)), 5, catalogo)
    sensorial, sequencial = plano.atendimentos or ()
    assert sensorial == AtendimentoDemanda(
        _SEN_F,
        SituacaoAtendimento.GARANTIDO_PELAS_ALTERNATIVAS,
        Atendimento.PARCIAL,
        motivo=MotivoAtendimento.SEM_COMBINACAO_COMPATIVEL,
    )
    rebaixado = AtendimentoDemanda(
        _SEN_F,
        SituacaoAtendimento.DEFINIDO,
        Atendimento.NENHUM,
        motivo=MotivoAtendimento.SEM_COMBINACAO_COMPATIVEL,
    )
    with pytest.raises(ValueError, match="depende dos cenários pendentes"):
        replace(plano, atendimentos=(rebaixado, sequencial))


# Consistência interna dos cenários pendentes


def _cenario(
    seq: Atendimento, sen: Atendimento, *especificacoes: EspecificacaoVisual
) -> Alternativa:
    return Alternativa(especificacoes, ((_SEQ_F, seq), (_SEN_F, sen)))


def _conflito(*alternativas: Alternativa) -> Conflito:
    return Conflito(CausaConflito.LIMITE_OPERACIONAL, 1, (_SEQ_F, _SEN_F), alternativas)


_MAPA = _especificacao()
_FLUXO = _especificacao(formatos=(Formato.FLUXOGRAMA_NUMERADO,))
_LINHA = _especificacao(formatos=(Formato.LINHA_DO_TEMPO,))


def test_alternativa_repetida_no_conflito_e_recusada() -> None:
    i, n = Atendimento.INTEGRAL, Atendimento.NENHUM
    with pytest.raises(ValueError, match="Alternativas repetidas"):
        _conflito(_cenario(i, n, _MAPA), _cenario(n, i, _MAPA))


def test_alternativa_repetida_em_outra_ordem_e_recusada() -> None:
    i, n = Atendimento.INTEGRAL, Atendimento.NENHUM
    with pytest.raises(ValueError, match="Alternativas repetidas"):
        Conflito(
            CausaConflito.LIMITE_OPERACIONAL,
            2,
            (_SEQ_F, _SEN_F),
            (_cenario(i, n, _MAPA, _FLUXO), _cenario(n, i, _FLUXO, _MAPA)),
        )


def test_opcao_equivalente_repetida_e_recusada() -> None:
    resultado = ((_GLO_F, Atendimento.INTEGRAL),)
    with pytest.raises(ValueError, match="Opções equivalentes repetidas"):
        OpcoesEquivalentes(1, resultado, ((_MAPA,), (_MAPA,)))


def test_alternativa_dominada_no_conflito_e_recusada() -> None:
    i, p, n = Atendimento.INTEGRAL, Atendimento.PARCIAL, Atendimento.NENHUM
    with pytest.raises(ValueError, match="Alternativa dominada"):
        _conflito(_cenario(i, p, _MAPA), _cenario(n, i, _FLUXO), _cenario(p, p, _LINHA))


def test_alternativa_dominada_entre_duas_e_recusada() -> None:
    i, p = Atendimento.INTEGRAL, Atendimento.PARCIAL
    # Sequencial é constante, então só Sensorial é declarada
    with pytest.raises(ValueError, match="Alternativa dominada"):
        Conflito(
            CausaConflito.LIMITE_OPERACIONAL,
            1,
            (_SEN_F,),
            (_cenario(i, i, _MAPA), _cenario(i, p, _FLUXO)),
        )


def test_alternativas_com_especificacao_residual_comum_sao_recusadas() -> None:
    i, n = Atendimento.INTEGRAL, Atendimento.NENHUM
    with pytest.raises(ValueError, match="seriam consenso"):
        Conflito(
            CausaConflito.LIMITE_OPERACIONAL,
            2,
            (_SEQ_F, _SEN_F),
            (_cenario(i, n, _MAPA, _FLUXO), _cenario(n, i, _MAPA, _LINHA)),
        )


def test_opcoes_com_especificacao_residual_comum_sao_recusadas() -> None:
    resultado = ((_GLO_F, Atendimento.INTEGRAL),)
    with pytest.raises(ValueError, match="seriam consenso"):
        OpcoesEquivalentes(2, resultado, ((_MAPA, _FLUXO), (_MAPA, _LINHA)))


def test_consenso_conta_as_copias_de_cada_especificacao() -> None:
    # Multiconjunto: duas cópias de um lado e uma do outro ainda deixam uma cópia em comum
    i, n = Atendimento.INTEGRAL, Atendimento.NENHUM
    with pytest.raises(ValueError, match="seriam consenso"):
        Conflito(
            CausaConflito.LIMITE_OPERACIONAL,
            2,
            (_SEQ_F, _SEN_F),
            (_cenario(i, n, _MAPA, _MAPA), _cenario(n, i, _MAPA, _FLUXO)),
        )
    aceito = Conflito(
        CausaConflito.LIMITE_OPERACIONAL,
        2,
        (_SEQ_F, _SEN_F),
        (_cenario(i, n, _MAPA, _MAPA), _cenario(n, i, _FLUXO, _LINHA)),
    )
    assert len(aceito.alternativas) == 2


def test_cenarios_validos_continuam_aceitos() -> None:
    i, p, n = Atendimento.INTEGRAL, Atendimento.PARCIAL, Atendimento.NENHUM
    trio = _conflito(_cenario(i, n, _MAPA), _cenario(n, i, _FLUXO), _cenario(p, p, _LINHA))
    assert len(trio.alternativas) == 3
    grupo = OpcoesEquivalentes(1, ((_GLO_F, i),), ((_MAPA,), (_FLUXO,), (_LINHA,)))
    assert len(grupo.opcoes) == 3
    conflito = (_E3_PLANO.conflitos or ())[0]
    assert replace(_E3_PLANO, conflitos=(replace(conflito),)) == _E3_PLANO


def test_cenarios_do_algoritmo_sao_distintos_sem_consenso_e_nao_dominados() -> None:
    conflitos = grupos = 0
    for demandas in _CONFIGURACOES_SINTETICAS:
        for maximo in (1, 2, 3):
            quantidade = calcular_quantidade(FaixaQuantidade(0, maximo), maximo, None)
            montagem = montar_visuais(demandas, (), quantidade)
            for c in montagem.conflitos:
                assert _nao_dominadas(c.alternativas) == list(c.alternativas)
                conflitos += 1
            grupos += len(montagem.opcoes_equivalentes)
    assert conflitos > 0 and grupos > 0


# Demandas declaradas no conflito e demandas avaliadas nas alternativas


def test_conflito_com_demanda_declarada_sem_avaliacao_e_recusado() -> None:
    i, n = Atendimento.INTEGRAL, Atendimento.NENHUM
    with pytest.raises(ValueError, match="sem avaliação"):
        Conflito(
            CausaConflito.LIMITE_OPERACIONAL,
            1,
            (_SEQ_F, _SEN_F, "zz.inexistente"),
            (_cenario(i, n, _MAPA), _cenario(n, i, _FLUXO)),
        )


def test_e3_com_id_inexistente_no_conflito_e_recusado() -> None:
    conflito = (_E3_PLANO.conflitos or ())[0]
    demandas = tuple(sorted((*conflito.demandas, "zz.inexistente")))
    with pytest.raises(ValueError, match="sem avaliação"):
        replace(_E3_PLANO, conflitos=(replace(conflito, demandas=demandas),))


def test_alternativas_avaliando_demandas_diferentes_sao_recusadas() -> None:
    i, n = Atendimento.INTEGRAL, Atendimento.NENHUM
    so_sequencial = Alternativa((_FLUXO,), ((_SEQ_F, n),))
    with pytest.raises(ValueError, match="mesmas demandas"):
        Conflito(
            CausaConflito.LIMITE_OPERACIONAL,
            1,
            (_SEQ_F,),
            (_cenario(i, n, _MAPA), so_sequencial),
        )


def test_conflito_com_correspondencia_exata_e_aceito() -> None:
    conflito = (_E3_PLANO.conflitos or ())[0]
    for alternativa in conflito.alternativas:
        assert tuple(i for i, _ in alternativa.resultado) == conflito.demandas
    i, n = Atendimento.INTEGRAL, Atendimento.NENHUM
    aceito = _conflito(_cenario(i, n, _MAPA), _cenario(n, i, _FLUXO))
    assert aceito.demandas == (_SEQ_F, _SEN_F)


def test_demanda_constante_fora_do_conflito_continua_aceita() -> None:
    # O algoritmo declara só as demandas que variam, e o resultado cobre o cenário completo
    i, p, n = Atendimento.INTEGRAL, Atendimento.PARCIAL, Atendimento.NENHUM
    primeira = Alternativa((_MAPA,), (("d0", i), ("d1", p), ("d2", i)))
    segunda = Alternativa((_FLUXO,), (("d0", n), ("d1", i), ("d2", i)))
    conflito = Conflito(CausaConflito.LIMITE_OPERACIONAL, 1, ("d0", "d1"), (primeira, segunda))
    assert conflito.demandas == ("d0", "d1")


# Presença das demandas em todos os cenários pendentes


def _plano_com_opcoes() -> PlanoDePersonalizacao:
    catalogo = _catalogo_com(
        percepcao_sensorial_forte={"demanda_visual": _so_parcial_em_dois_formatos()},
        compreensao_sequencial_forte={
            "demanda_visual": DemandaVisual(
                integral=(CriterioVisual(frozenset({Formato.LINHA_DO_TEMPO})),)
            )
        },
    )
    return montar_plano(_perfil(_A, _SEN, _VIS, _SEQ, (1, 11, 5, 11)), 5, catalogo)


def test_demanda_ausente_das_opcoes_nao_passa_por_definida() -> None:
    plano = _plano_com_opcoes()
    grupo = (plano.opcoes_equivalentes or ())[0]
    sem_sensorial = tuple((i, r) for i, r in grupo.resultado if i != _SEN_F)
    _, sequencial = plano.atendimentos or ()
    definido = AtendimentoDemanda(
        _SEN_F,
        SituacaoAtendimento.DEFINIDO,
        Atendimento.NENHUM,
        motivo=MotivoAtendimento.SEM_COMBINACAO_COMPATIVEL,
    )
    with pytest.raises(ValueError, match="todas as demandas atribuíveis"):
        replace(
            plano,
            opcoes_equivalentes=(replace(grupo, resultado=sem_sensorial),),
            atendimentos=(definido, sequencial),
        )


def test_demanda_sem_combinacao_fica_fora_dos_cenarios_e_e_aceita() -> None:
    impossivel = DemandaVisual(integral=(CriterioVisual(frozenset({Formato.ESQUEMA_DE_APOIO})),))
    catalogo = replace(
        _catalogo_dois_jeitos(),
        regras=tuple(
            replace(r, demanda_visual=impossivel) if r.id == _SEN_F else r
            for r in _catalogo_dois_jeitos().regras
        ),
    )
    plano = montar_plano(_perfil(_A, _SEN, _VIS, _SEQ, (1, 11, 1, 11)), 5, catalogo)
    grupo = (plano.opcoes_equivalentes or ())[0]
    assert _SEN_F not in dict(grupo.resultado)
    sensorial = {a.demanda_id: a for a in plano.atendimentos or ()}[_SEN_F]
    assert sensorial == AtendimentoDemanda(
        _SEN_F,
        SituacaoAtendimento.DEFINIDO,
        Atendimento.NENHUM,
        motivo=MotivoAtendimento.SEM_COMBINACAO_COMPATIVEL,
    )


# Demandas do conflito são exatamente as que variam entre as alternativas


def _tres(d2_primeira: Atendimento, d2_segunda: Atendimento) -> tuple[Alternativa, Alternativa]:
    i, p, n = Atendimento.INTEGRAL, Atendimento.PARCIAL, Atendimento.NENHUM
    primeira = Alternativa((_MAPA,), (("d0", i), ("d1", p), ("d2", d2_primeira)))
    segunda = Alternativa((_FLUXO,), (("d0", n), ("d1", i), ("d2", d2_segunda)))
    return primeira, segunda


def test_demanda_variavel_declarada_e_aceita() -> None:
    i, p = Atendimento.INTEGRAL, Atendimento.PARCIAL
    conflito = Conflito(CausaConflito.LIMITE_OPERACIONAL, 1, ("d0", "d1", "d2"), _tres(i, p))
    assert conflito.demandas == ("d0", "d1", "d2")


def test_demanda_constante_omitida_e_aceita() -> None:
    i = Atendimento.INTEGRAL
    conflito = Conflito(CausaConflito.LIMITE_OPERACIONAL, 1, ("d0", "d1"), _tres(i, i))
    assert conflito.demandas == ("d0", "d1")
    assert all(a.resultado_de("d2") is i for a in conflito.alternativas)


def test_demanda_variavel_omitida_do_conflito_e_recusada() -> None:
    i, p = Atendimento.INTEGRAL, Atendimento.PARCIAL
    with pytest.raises(ValueError, match="exatamente as que variam"):
        Conflito(CausaConflito.LIMITE_OPERACIONAL, 1, ("d0", "d1"), _tres(i, p))


def test_demanda_constante_incluida_no_conflito_e_recusada() -> None:
    i = Atendimento.INTEGRAL
    with pytest.raises(ValueError, match="exatamente as que variam"):
        Conflito(CausaConflito.LIMITE_OPERACIONAL, 1, ("d0", "d1", "d2"), _tres(i, i))


def test_conflitos_do_algoritmo_declaram_exatamente_as_demandas_que_variam() -> None:
    constantes = 0
    for demandas in _CONFIGURACOES_SINTETICAS:
        for maximo in (1, 2, 3):
            quantidade = calcular_quantidade(FaixaQuantidade(0, maximo), maximo, None)
            for c in montar_visuais(demandas, (), quantidade).conflitos:
                ids = [i for i, _ in c.alternativas[0].resultado]
                variam = [i for i in ids if len({a.resultado_de(i) for a in c.alternativas}) > 1]
                assert c.demandas == tuple(variam)
                constantes += len(ids) > len(variam)
    assert constantes > 0
    conflito = (_E3_PLANO.conflitos or ())[0]
    assert conflito.demandas == (_SEQ_F, _SEN_F)
