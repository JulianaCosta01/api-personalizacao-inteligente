import ast
import re
from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest

from domain.perfil.dimensoes import Compreensao, Entrada, EstiloProcessamento, Percepcao
from domain.personalizacao import plano, regras
from domain.personalizacao.intensidade import Intensidade, Lado
from domain.personalizacao.regras import (
    CATALOGO,
    COMBINACOES_VALIDAS,
    FORMATOS_VAGA_MINIMA,
    STATUS_CATALOGO,
    SUFIXO_PROPOSTA,
    VERSAO_REGRAS,
    Abrangencia,
    Acompanhamento,
    Atendimento,
    Catalogo,
    Conteudo,
    CriterioVisual,
    DecisaoRevisao,
    DemandaAcompanhamento,
    DemandaVisual,
    Dimensao,
    FaixaQuantidade,
    Formato,
    NivelRegra,
    OrigemRegra,
    Regra,
    RevisaoRegra,
    StatusRegra,
    avaliar_atendimento,
    combinacao_valida,
    hash_catalogo,
    hash_conteudo,
    ordem_atendimento,
)

# Trocar uma regra sem trocar VERSAO_REGRAS quebra este teste de propósito
_HASH_POR_VERSAO = {
    "2026.11.0-proposta": "cc89d8a9aace346236a19044832b1cef2c59f5bcee233d259d623d04b7011a90",
}

_LADOS: tuple[Lado, ...] = (*EstiloProcessamento, *Percepcao, *Entrada, *Compreensao)


def _regra(lado: Lado, intensidade: Intensidade) -> Regra:
    regra = CATALOGO.regra_para(lado, intensidade)
    assert regra is not None
    return regra


def _revisao(regra: Regra) -> RevisaoRegra:
    return RevisaoRegra(
        data=date(2026, 12, 3),
        instancia="equipe do LINT",
        decisao=DecisaoRevisao.APROVADA,
        referencia="ata 2026-12-03",
        hash_conteudo=hash_conteudo(regra),
    )


# Catálogo


@pytest.mark.parametrize("lado", _LADOS)
@pytest.mark.parametrize("intensidade", [Intensidade.MODERADA, Intensidade.FORTE])
def test_todo_lado_tem_regra_moderada_e_forte(lado: Lado, intensidade: Intensidade) -> None:
    regra = _regra(lado, intensidade)
    assert regra.lado is lado
    assert regra.intensidade is intensidade


@pytest.mark.parametrize("lado", _LADOS)
def test_nenhum_lado_tem_regra_equilibrada(lado: Lado) -> None:
    assert CATALOGO.regra_para(lado, Intensidade.EQUILIBRADA) is None


def test_catalogo_tem_exatamente_dezesseis_regras_com_ids_unicos() -> None:
    ids = [r.id for r in CATALOGO.regras]
    assert len(ids) == 16
    assert len(set(ids)) == 16


def test_ids_seguem_o_padrao() -> None:
    padrao = re.compile(
        r"^(estilo_processamento|percepcao|entrada|compreensao)\.[a-z]+\.(moderada|forte)$"
    )
    assert all(padrao.match(r.id) for r in CATALOGO.regras)


def test_nivel_segue_a_intensidade() -> None:
    for regra in CATALOGO.regras:
        esperado = (
            NivelRegra.PREFERENCIA
            if regra.intensidade is Intensidade.MODERADA
            else NivelRegra.EXIGENCIA
        )
        assert regra.nivel is esperado


def test_todas_as_regras_sao_proposta_sem_revisao() -> None:
    assert all(r.status is StatusRegra.PROPOSTA for r in CATALOGO.regras)
    assert all(r.revisao is None for r in CATALOGO.regras)


def test_catalogo_se_declara_proposta() -> None:
    assert CATALOGO.versao == VERSAO_REGRAS
    assert CATALOGO.status == STATUS_CATALOGO == "proposta, sem validação pedagógica"


def test_sufixo_de_proposta_acompanha_as_revisoes() -> None:
    algum_pendente = any(r.status is StatusRegra.PROPOSTA for r in CATALOGO.regras)
    assert VERSAO_REGRAS.endswith(SUFIXO_PROPOSTA) == algum_pendente


def test_origem_moderada_e_prompt_atual_e_forte_e_tabela_da_equipe() -> None:
    for regra in CATALOGO.regras:
        esperada = (
            OrigemRegra.PROMPT_ATUAL
            if regra.intensidade is Intensidade.MODERADA
            else OrigemRegra.TABELA_DA_EQUIPE
        )
        assert regra.origem is esperada


_AFIRMACAO_DE_VALIDACAO = re.compile(
    r"validad|validaç|comprovad|cientific|científic|evidência|baseado em pesquisa",
    re.IGNORECASE,
)


def _afirma_validacao(texto: str) -> bool:
    # Só a negação explícita ("sem validação") é aceita
    return any(
        not texto[: m.start()].lower().endswith("sem ")
        for m in _AFIRMACAO_DE_VALIDACAO.finditer(texto)
    )


def test_deteccao_de_afirmacao_aceita_so_a_negacao() -> None:
    assert not _afirma_validacao("proposta sem validação pedagógica")
    assert _afirma_validacao("Regra validada pela equipe")
    assert _afirma_validacao("comprovado cientificamente")
    assert _afirma_validacao("sem validação, mas com evidência científica")


def test_catalogo_nao_se_apresenta_como_validado() -> None:
    # Estrutura: nada no catálogo marca uma regra como revisada ou a versão como final
    assert all(r.status is StatusRegra.PROPOSTA and r.revisao is None for r in CATALOGO.regras)
    assert VERSAO_REGRAS.endswith(SUFIXO_PROPOSTA)
    assert "sem validação" in CATALOGO.status
    assert {r.origem for r in CATALOGO.regras} <= {
        OrigemRegra.PROMPT_ATUAL,
        OrigemRegra.TABELA_DA_EQUIPE,
    }


@pytest.mark.parametrize("modulo", [regras, plano])
def test_nenhum_texto_dos_modulos_afirma_validacao(modulo: object) -> None:
    # Todos os textos e docstrings do módulo, não só as instruções das regras
    arvore = ast.parse(Path(str(getattr(modulo, "__file__", ""))).read_text(encoding="utf-8"))
    textos = [
        no.value
        for no in ast.walk(arvore)
        if isinstance(no, ast.Constant) and isinstance(no.value, str)
    ]
    assert textos
    assert [t for t in textos if _afirma_validacao(t)] == []


def test_instrucoes_nao_afirmam_validacao() -> None:
    for regra in CATALOGO.regras:
        assert not _afirma_validacao(regra.instrucao), regra.id


def test_hash_do_catalogo_bate_com_a_versao() -> None:
    assert hash_catalogo(CATALOGO) == _HASH_POR_VERSAO[VERSAO_REGRAS]


def test_hash_do_catalogo_muda_quando_uma_regra_muda() -> None:
    alterada = replace(CATALOGO.regras[0], instrucao="Outro texto.")
    outro = replace(CATALOGO, regras=(alterada, *CATALOGO.regras[1:]))
    assert hash_catalogo(outro) != hash_catalogo(CATALOGO)


def test_componentes_por_dimensao() -> None:
    for regra in CATALOGO.regras:
        assert (regra.demanda_visual is not None) == (
            regra.dimensao in (Dimensao.PERCEPCAO, Dimensao.COMPREENSAO)
        )
        assert (regra.demanda_acompanhamento is not None) == (
            regra.dimensao is Dimensao.ESTILO_PROCESSAMENTO
        )
        assert (regra.faixa_quantidade is not None) == (regra.dimensao is Dimensao.ENTRADA)


@pytest.mark.parametrize(
    ("lado", "intensidade", "acompanhamento", "abrangencia"),
    [
        (
            EstiloProcessamento.ATIVO,
            Intensidade.MODERADA,
            Acompanhamento.TAREFA,
            Abrangencia.ALGUM_VISUAL,
        ),
        (
            EstiloProcessamento.ATIVO,
            Intensidade.FORTE,
            Acompanhamento.TAREFA,
            Abrangencia.TODOS_OS_VISUAIS,
        ),
        (
            EstiloProcessamento.REFLEXIVO,
            Intensidade.MODERADA,
            Acompanhamento.ANOTACOES_E_PERGUNTA,
            Abrangencia.ALGUM_VISUAL,
        ),
        (
            EstiloProcessamento.REFLEXIVO,
            Intensidade.FORTE,
            Acompanhamento.ANOTACOES_E_PERGUNTA,
            Abrangencia.TODOS_OS_VISUAIS,
        ),
    ],
)
def test_acompanhamento_e_abrangencia_de_processamento(
    lado: EstiloProcessamento,
    intensidade: Intensidade,
    acompanhamento: Acompanhamento,
    abrangencia: Abrangencia,
) -> None:
    demanda = _regra(lado, intensidade).demanda_acompanhamento
    assert demanda == DemandaAcompanhamento(acompanhamento, abrangencia)


@pytest.mark.parametrize(
    ("lado", "intensidade", "faixa"),
    [
        (Entrada.VISUAL, Intensidade.FORTE, (3, 5)),
        (Entrada.VISUAL, Intensidade.MODERADA, (2, 3)),
        (Entrada.VERBAL, Intensidade.MODERADA, (1, 1)),
        (Entrada.VERBAL, Intensidade.FORTE, (0, 1)),
    ],
)
def test_faixas_de_quantidade_da_entrada(
    lado: Entrada, intensidade: Intensidade, faixa: tuple[int, int]
) -> None:
    assert _regra(lado, intensidade).faixa_quantidade == FaixaQuantidade(*faixa)


def test_entrada_equilibrada_usa_faixa_de_um_a_dois() -> None:
    assert CATALOGO.faixa_entrada_equilibrada == FaixaQuantidade(1, 2)


def test_toda_demanda_visual_real_e_satisfazivel_sozinha() -> None:
    for regra in CATALOGO.regras:
        if regra.demanda_visual is None:
            continue
        pares = [(f, c) for f in Formato for c in Conteudo if combinacao_valida(f, c)]
        assert any(regra.demanda_visual.avaliar(f, c) is Atendimento.INTEGRAL for f, c in pares), (
            regra.id
        )


# Vocabulário


def test_combinacoes_validas() -> None:
    assert COMBINACOES_VALIDAS[Formato.FOTO_REAL] == {Conteudo.CONCRETO}
    assert COMBINACOES_VALIDAS[Formato.ESQUEMA_DE_APOIO] == {Conteudo.NEUTRO}
    for formato in (
        Formato.FLUXOGRAMA_NUMERADO,
        Formato.LINHA_DO_TEMPO,
        Formato.MAPA_MENTAL,
        Formato.MAPA_DE_CONCEITOS,
    ):
        assert COMBINACOES_VALIDAS[formato] == set(Conteudo)


def test_formatos_da_vaga_minima() -> None:
    assert FORMATOS_VAGA_MINIMA == (
        Formato.FLUXOGRAMA_NUMERADO,
        Formato.LINHA_DO_TEMPO,
        Formato.MAPA_MENTAL,
        Formato.MAPA_DE_CONCEITOS,
    )


def test_criterios_usam_so_o_vocabulario_fechado() -> None:
    for regra in CATALOGO.regras:
        if regra.demanda_visual is None:
            continue
        for criterio in (*regra.demanda_visual.integral, *regra.demanda_visual.parcial):
            assert criterio.formatos is None or criterio.formatos <= set(Formato)
            assert criterio.conteudos is None or criterio.conteudos <= set(Conteudo)


def test_escala_ordinal_de_atendimento() -> None:
    assert (
        ordem_atendimento(Atendimento.INTEGRAL)
        > ordem_atendimento(Atendimento.PARCIAL)
        > ordem_atendimento(Atendimento.NENHUM)
    )


# Atendimento definido pelo catálogo

_F = Formato
_C = Conteudo


@pytest.mark.parametrize(
    ("lado", "formatos", "conteudo", "esperado"),
    [
        (Compreensao.SEQUENCIAL, [_F.FLUXOGRAMA_NUMERADO], _C.NEUTRO, Atendimento.INTEGRAL),
        (Compreensao.SEQUENCIAL, [_F.LINHA_DO_TEMPO], _C.CONCRETO, Atendimento.INTEGRAL),
        (Compreensao.SEQUENCIAL, [_F.MAPA_MENTAL], _C.NEUTRO, Atendimento.NENHUM),
        (Compreensao.GLOBAL, [_F.MAPA_MENTAL], _C.NEUTRO, Atendimento.INTEGRAL),
        (Compreensao.GLOBAL, [_F.MAPA_DE_CONCEITOS], _C.CONCEITUAL, Atendimento.PARCIAL),
        (Compreensao.GLOBAL, [_F.FOTO_REAL], _C.CONCRETO, Atendimento.NENHUM),
        (Percepcao.SENSORIAL, [_F.FOTO_REAL], _C.CONCRETO, Atendimento.INTEGRAL),
        (Percepcao.SENSORIAL, [_F.FLUXOGRAMA_NUMERADO], _C.CONCRETO, Atendimento.PARCIAL),
        (Percepcao.SENSORIAL, [_F.FLUXOGRAMA_NUMERADO], _C.NEUTRO, Atendimento.NENHUM),
        (Percepcao.INTUITIVO, [_F.MAPA_DE_CONCEITOS], _C.CONCEITUAL, Atendimento.INTEGRAL),
        (Percepcao.INTUITIVO, [_F.MAPA_DE_CONCEITOS], _C.NEUTRO, Atendimento.NENHUM),
        (Percepcao.INTUITIVO, [_F.MAPA_MENTAL], _C.CONCEITUAL, Atendimento.PARCIAL),
        (Percepcao.INTUITIVO, [_F.FOTO_REAL], _C.CONCRETO, Atendimento.NENHUM),
    ],
)
def test_atendimento_por_demanda(
    lado: Lado, formatos: list[Formato], conteudo: Conteudo, esperado: Atendimento
) -> None:
    demanda = _regra(lado, Intensidade.FORTE).demanda_visual
    assert demanda is not None
    assert avaliar_atendimento(demanda, formatos, conteudo) is esperado


def test_com_varios_formatos_so_e_integral_se_todos_atendem() -> None:
    sequencial = _regra(Compreensao.SEQUENCIAL, Intensidade.FORTE).demanda_visual
    sensorial = _regra(Percepcao.SENSORIAL, Intensidade.FORTE).demanda_visual
    assert sequencial is not None and sensorial is not None
    pares = [_F.FLUXOGRAMA_NUMERADO, _F.LINHA_DO_TEMPO]
    assert avaliar_atendimento(sequencial, pares, _C.CONCRETO) is Atendimento.INTEGRAL
    assert avaliar_atendimento(sensorial, pares, _C.CONCRETO) is Atendimento.PARCIAL
    misto = [_F.FLUXOGRAMA_NUMERADO, _F.MAPA_MENTAL]
    assert avaliar_atendimento(sequencial, misto, _C.NEUTRO) is Atendimento.NENHUM


def test_moderada_e_forte_tem_a_mesma_demanda_visual() -> None:
    for lado in (*Percepcao, *Compreensao):
        assert (
            _regra(lado, Intensidade.MODERADA).demanda_visual
            == _regra(lado, Intensidade.FORTE).demanda_visual
        )


def test_esquema_de_apoio_nao_atende_nenhuma_demanda() -> None:
    for regra in CATALOGO.regras:
        if regra.demanda_visual is not None:
            assert (
                avaliar_atendimento(regra.demanda_visual, [_F.ESQUEMA_DE_APOIO], _C.NEUTRO)
                is Atendimento.NENHUM
            )


def test_criterio_sem_restricao_aceita_qualquer_valor() -> None:
    assert CriterioVisual().atende(_F.MAPA_MENTAL, _C.CONCRETO)


# Revisão do catálogo


def test_regra_revisada_com_hash_correto_e_aceita() -> None:
    regra = _regra(Compreensao.GLOBAL, Intensidade.FORTE)
    revisada = replace(regra, status=StatusRegra.REVISADA, revisao=_revisao(regra))
    assert revisada.status is StatusRegra.REVISADA


def test_conteudo_alterado_depois_da_revisao_e_recusado() -> None:
    regra = _regra(Compreensao.GLOBAL, Intensidade.FORTE)
    revisada = replace(regra, status=StatusRegra.REVISADA, revisao=_revisao(regra))
    with pytest.raises(ValueError, match="mudou depois da revisão"):
        replace(revisada, instrucao="Texto alterado depois da revisão.")


def test_revisada_sem_revisao_e_recusada() -> None:
    with pytest.raises(ValueError):
        replace(_regra(Compreensao.GLOBAL, Intensidade.FORTE), status=StatusRegra.REVISADA)


def test_proposta_com_revisao_e_recusada() -> None:
    regra = _regra(Compreensao.GLOBAL, Intensidade.FORTE)
    with pytest.raises(ValueError):
        replace(regra, revisao=_revisao(regra))


def test_hash_da_regra_ignora_status_e_revisao() -> None:
    regra = _regra(Compreensao.GLOBAL, Intensidade.FORTE)
    revisada = replace(regra, status=StatusRegra.REVISADA, revisao=_revisao(regra))
    assert hash_conteudo(revisada) == hash_conteudo(regra)


def test_revisao_exige_instancia_e_referencia() -> None:
    with pytest.raises(ValueError):
        RevisaoRegra(date(2026, 12, 3), " ", DecisaoRevisao.APROVADA, "ata", "x")


# Validações da regra e do catálogo


def test_regra_equilibrada_e_recusada() -> None:
    with pytest.raises(ValueError, match="equilibrada"):
        Regra(
            Dimensao.ENTRADA,
            Entrada.VISUAL,
            Intensidade.EQUILIBRADA,
            "Texto.",
            OrigemRegra.PROPOSTA_NOVA,
            faixa_quantidade=FaixaQuantidade(1, 2),
        )


def test_lado_fora_da_dimensao_e_recusado() -> None:
    with pytest.raises(ValueError, match="não pertence"):
        Regra(
            Dimensao.PERCEPCAO,
            Entrada.VISUAL,
            Intensidade.FORTE,
            "Texto.",
            OrigemRegra.PROPOSTA_NOVA,
            demanda_visual=DemandaVisual(integral=(CriterioVisual(),)),
        )


def test_demanda_visual_fora_de_percepcao_e_compreensao_e_recusada() -> None:
    with pytest.raises(ValueError, match="demanda visual"):
        Regra(
            Dimensao.ENTRADA,
            Entrada.VISUAL,
            Intensidade.FORTE,
            "Texto.",
            OrigemRegra.PROPOSTA_NOVA,
            demanda_visual=DemandaVisual(integral=(CriterioVisual(),)),
            faixa_quantidade=FaixaQuantidade(1, 2),
        )


def test_catalogo_recusa_regra_duplicada() -> None:
    with pytest.raises(ValueError, match="mais de uma regra"):
        Catalogo("x", "y", (CATALOGO.regras[0], CATALOGO.regras[0]), FaixaQuantidade(1, 2))


@pytest.mark.parametrize("faixa", [(-1, 2), (3, 2), (True, 2)])
def test_faixa_invalida_e_recusada(faixa: tuple[int, int]) -> None:
    with pytest.raises(ValueError):
        FaixaQuantidade(*faixa)


def test_demanda_de_acompanhamento_precisa_de_acompanhamento() -> None:
    with pytest.raises(ValueError):
        DemandaAcompanhamento(Acompanhamento.NENHUM, Abrangencia.ALGUM_VISUAL)


# Isolamento


_BIBLIOTECA_PERMITIDA = {
    "collections",
    "dataclasses",
    "datetime",
    "enum",
    "functools",
    "hashlib",
    "itertools",
    "json",
    "types",
    "typing",
    "uuid",
}
_RAIZ_SRC = Path(regras.__file__).resolve().parents[2]


def _imports(caminho: Path) -> set[str]:
    arvore = ast.parse(caminho.read_text(encoding="utf-8"))
    nomes: set[str] = set()
    for no in ast.walk(arvore):
        if isinstance(no, ast.ImportFrom) and no.module:
            nomes.add(no.module)
        elif isinstance(no, ast.Import):
            nomes.update(a.name for a in no.names)
    return nomes


def test_dependencias_do_dominio_ficam_na_lista_permitida() -> None:
    # Percorre também os módulos de domínio importados, para pegar dependências indiretas
    pendentes = [Path(regras.__file__), Path(plano.__file__)]
    visitados: set[Path] = set()
    while pendentes:
        caminho = pendentes.pop().resolve()
        if caminho in visitados:
            continue
        visitados.add(caminho)
        for nome in _imports(caminho):
            raiz = nome.split(".")[0]
            if raiz == "domain":
                alvo = _RAIZ_SRC / Path(*nome.split("."))
                pendentes.append(
                    alvo.with_suffix(".py")
                    if alvo.with_suffix(".py").exists()
                    else alvo / "__init__.py"
                )
            else:
                assert raiz in _BIBLIOTECA_PERMITIDA, f"{caminho.name} importa {nome}"
    assert any(p.name == "perfil.py" for p in visitados)


# Demanda visual protegida contra mutação das listas recebidas


def test_demanda_visual_nao_muda_quando_as_listas_originais_mudam() -> None:
    mapa = CriterioVisual(frozenset({Formato.MAPA_MENTAL}))
    linha = CriterioVisual(frozenset({Formato.LINHA_DO_TEMPO}))
    integral, parcial = [mapa], [linha]
    demanda = DemandaVisual(integral, parcial)  # type: ignore[arg-type]
    integral.clear()
    parcial.append(mapa)
    assert demanda.integral == (mapa,) and demanda.parcial == (linha,)
    assert demanda.avaliar(Formato.MAPA_MENTAL, Conteudo.NEUTRO) is Atendimento.INTEGRAL
    assert demanda.avaliar(Formato.LINHA_DO_TEMPO, Conteudo.NEUTRO) is Atendimento.PARCIAL
    assert hash(demanda) == hash(DemandaVisual((mapa,), (linha,)))


def test_demanda_visual_aceita_gerador_e_guarda_tupla() -> None:
    criterios = (CriterioVisual(frozenset({f})) for f in (Formato.MAPA_MENTAL,))
    demanda = DemandaVisual(criterios)  # type: ignore[arg-type]
    assert isinstance(demanda.integral, tuple) and isinstance(demanda.parcial, tuple)
    assert len(demanda.integral) == 1


@pytest.mark.parametrize(
    ("integral", "parcial"),
    [
        ([Formato.MAPA_MENTAL], []),
        ([], ["MAPA_MENTAL"]),
        ([CriterioVisual(frozenset({Formato.MAPA_MENTAL})), None], []),
    ],
)
def test_demanda_visual_com_elemento_invalido_e_recusada(
    integral: list[object], parcial: list[object]
) -> None:
    with pytest.raises(ValueError, match="precisam ser CriterioVisual"):
        DemandaVisual(integral, parcial)  # type: ignore[arg-type]


def test_demandas_do_catalogo_ficam_em_tuplas_e_o_hash_nao_muda() -> None:
    for regra in CATALOGO.regras:
        if regra.demanda_visual is not None:
            assert isinstance(regra.demanda_visual.integral, tuple)
            assert isinstance(regra.demanda_visual.parcial, tuple)
    assert hash_catalogo(CATALOGO) == _HASH_POR_VERSAO[VERSAO_REGRAS]


# Critério visual protegido contra mutação dos conjuntos recebidos


def test_criterio_nao_muda_quando_o_set_original_muda() -> None:
    formatos = {Formato.MAPA_MENTAL}
    conteudos = {Conteudo.NEUTRO}
    criterio = CriterioVisual(formatos, conteudos)  # type: ignore[arg-type]
    formatos.add(Formato.LINHA_DO_TEMPO)
    conteudos.clear()
    assert criterio.formatos == frozenset({Formato.MAPA_MENTAL})
    assert criterio.conteudos == frozenset({Conteudo.NEUTRO})
    assert not criterio.atende(Formato.LINHA_DO_TEMPO, Conteudo.NEUTRO)
    assert criterio.atende(Formato.MAPA_MENTAL, Conteudo.NEUTRO)


def test_criterio_aceita_frozenset_e_none() -> None:
    formatos = frozenset({Formato.MAPA_MENTAL})
    criterio = CriterioVisual(formatos)
    assert criterio.formatos is formatos and criterio.conteudos is None
    assert CriterioVisual() == CriterioVisual(None, None)


@pytest.mark.parametrize(
    ("formatos", "conteudos", "mensagem"),
    [
        ({"MAPA_MENTAL"}, None, "Formato"),
        ({Formato.MAPA_MENTAL, None}, None, "Formato"),
        (None, {Conteudo.NEUTRO, 1}, "Conteudo"),
        ({Conteudo.NEUTRO}, None, "Formato"),
    ],
)
def test_criterio_com_elemento_invalido_e_recusado(
    formatos: object, conteudos: object, mensagem: str
) -> None:
    with pytest.raises(ValueError, match=mensagem):
        CriterioVisual(formatos, conteudos)  # type: ignore[arg-type]


def test_hash_do_criterio_nao_depende_do_tipo_do_conjunto() -> None:
    de_set = CriterioVisual({Formato.MAPA_MENTAL}, {Conteudo.NEUTRO})  # type: ignore[arg-type]
    de_frozenset = CriterioVisual(frozenset({Formato.MAPA_MENTAL}), frozenset({Conteudo.NEUTRO}))
    assert de_set == de_frozenset and hash(de_set) == hash(de_frozenset)
    demanda = DemandaVisual((de_set,))
    assert hash(demanda) == hash(DemandaVisual((de_frozenset,)))
    assert hash_catalogo(CATALOGO) == _HASH_POR_VERSAO[VERSAO_REGRAS]


# Conjunto vazio no critério visual


@pytest.mark.parametrize(
    ("formatos", "conteudos", "mensagem"),
    [
        (frozenset(), None, "formatos do critério não podem ser vazios"),
        (None, frozenset(), "conteúdos do critério não podem ser vazios"),
        (set(), None, "formatos do critério não podem ser vazios"),
        (None, [], "conteúdos do critério não podem ser vazios"),
    ],
)
def test_criterio_com_conjunto_vazio_e_recusado(
    formatos: object, conteudos: object, mensagem: str
) -> None:
    with pytest.raises(ValueError, match=mensagem):
        CriterioVisual(formatos, conteudos)  # type: ignore[arg-type]


def test_criterio_com_none_ou_conjunto_nao_vazio_continua_valido() -> None:
    qualquer = CriterioVisual(None, None)
    assert qualquer.atende(Formato.MAPA_MENTAL, Conteudo.NEUTRO)
    restrito = CriterioVisual(frozenset({Formato.MAPA_MENTAL}), frozenset({Conteudo.NEUTRO}))
    assert restrito.atende(Formato.MAPA_MENTAL, Conteudo.NEUTRO)
    assert not restrito.atende(Formato.LINHA_DO_TEMPO, Conteudo.NEUTRO)
    assert not restrito.atende(Formato.MAPA_MENTAL, Conteudo.CONCRETO)


def _com_criterio(regra: Regra, criterio: CriterioVisual) -> Regra:
    return replace(regra, demanda_visual=DemandaVisual((criterio,)))


@pytest.mark.parametrize(
    "restrito",
    [
        CriterioVisual(frozenset({Formato.MAPA_MENTAL}), None),
        CriterioVisual(None, frozenset({Conteudo.NEUTRO})),
    ],
)
def test_troca_entre_none_e_conjunto_muda_os_hashes_e_quebra_a_revisao(
    restrito: CriterioVisual,
) -> None:
    regra = _regra(Compreensao.GLOBAL, Intensidade.FORTE)
    livre = _com_criterio(regra, CriterioVisual(None, None))
    trocada = _com_criterio(regra, restrito)
    assert hash_conteudo(livre) != hash_conteudo(trocada)
    catalogo = replace(
        CATALOGO, regras=tuple(livre if r.id == regra.id else r for r in CATALOGO.regras)
    )
    outro = replace(
        CATALOGO, regras=tuple(trocada if r.id == regra.id else r for r in CATALOGO.regras)
    )
    assert hash_catalogo(catalogo) != hash_catalogo(outro)
    revisada = replace(livre, status=StatusRegra.REVISADA, revisao=_revisao(livre))
    with pytest.raises(ValueError, match="mudou depois da revisão"):
        replace(revisada, demanda_visual=trocada.demanda_visual)


def test_catalogo_real_nao_tem_conjunto_vazio_e_o_hash_nao_muda() -> None:
    for regra in CATALOGO.regras:
        if regra.demanda_visual is None:
            continue
        for criterio in (*regra.demanda_visual.integral, *regra.demanda_visual.parcial):
            assert criterio.formatos is None or criterio.formatos
            assert criterio.conteudos is None or criterio.conteudos
    assert hash_catalogo(CATALOGO) == _HASH_POR_VERSAO[VERSAO_REGRAS]
    assert hash_catalogo(CATALOGO).startswith("cc89d8a9aace")
