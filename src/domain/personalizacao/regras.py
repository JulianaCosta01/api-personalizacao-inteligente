"""Catálogo de regras de personalização, ainda como proposta sem validação pedagógica"""

import hashlib
import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from typing import Any

from domain.perfil.dimensoes import Compreensao, Entrada, EstiloProcessamento, Percepcao
from domain.personalizacao.intensidade import Intensidade, Lado

VERSAO_REGRAS = "2026.11.0-proposta"
STATUS_CATALOGO = "proposta, sem validação pedagógica"
SUFIXO_PROPOSTA = "-proposta"


class Dimensao(StrEnum):
    ESTILO_PROCESSAMENTO = "estilo_processamento"
    PERCEPCAO = "percepcao"
    ENTRADA = "entrada"
    COMPREENSAO = "compreensao"


# Mesma ordem das dimensões no perfil, usada só para a saída ser determinística
ORDEM_DIMENSOES: tuple[Dimensao, ...] = tuple(Dimensao)

_DIMENSAO_POR_TIPO: Mapping[type, Dimensao] = {
    EstiloProcessamento: Dimensao.ESTILO_PROCESSAMENTO,
    Percepcao: Dimensao.PERCEPCAO,
    Entrada: Dimensao.ENTRADA,
    Compreensao: Dimensao.COMPREENSAO,
}


def dimensao_do_lado(lado: Lado) -> Dimensao:
    return _DIMENSAO_POR_TIPO[type(lado)]


class Formato(StrEnum):
    FLUXOGRAMA_NUMERADO = "FLUXOGRAMA_NUMERADO"
    LINHA_DO_TEMPO = "LINHA_DO_TEMPO"
    MAPA_MENTAL = "MAPA_MENTAL"
    MAPA_DE_CONCEITOS = "MAPA_DE_CONCEITOS"
    FOTO_REAL = "FOTO_REAL"
    ESQUEMA_DE_APOIO = "ESQUEMA_DE_APOIO"


class Conteudo(StrEnum):
    CONCRETO = "CONCRETO"
    CONCEITUAL = "CONCEITUAL"
    NEUTRO = "NEUTRO"


class Acompanhamento(StrEnum):
    TAREFA = "TAREFA"
    ANOTACOES_E_PERGUNTA = "ANOTACOES_E_PERGUNTA"
    NENHUM = "NENHUM"


class Atendimento(StrEnum):
    INTEGRAL = "INTEGRAL"
    PARCIAL = "PARCIAL"
    NENHUM = "NENHUM"


# Escala ordinal dentro de uma mesma demanda, sem pesos e sem comparar dimensões
_ORDEM_ATENDIMENTO: Mapping[Atendimento, int] = {
    Atendimento.NENHUM: 0,
    Atendimento.PARCIAL: 1,
    Atendimento.INTEGRAL: 2,
}


def ordem_atendimento(atendimento: Atendimento) -> int:
    return _ORDEM_ATENDIMENTO[atendimento]


class Abrangencia(StrEnum):
    ALGUM_VISUAL = "ALGUM_VISUAL"
    TODOS_OS_VISUAIS = "TODOS_OS_VISUAIS"


class NivelRegra(StrEnum):
    PREFERENCIA = "PREFERENCIA"
    EXIGENCIA = "EXIGENCIA"


class StatusRegra(StrEnum):
    PROPOSTA = "PROPOSTA"
    REVISADA = "REVISADA"


class OrigemRegra(StrEnum):
    PROMPT_ATUAL = "PROMPT_ATUAL"
    TABELA_DA_EQUIPE = "TABELA_DA_EQUIPE"
    PROPOSTA_NOVA = "PROPOSTA_NOVA"


class DecisaoRevisao(StrEnum):
    APROVADA = "APROVADA"
    APROVADA_COM_AJUSTES = "APROVADA_COM_AJUSTES"


_DIAGRAMAS = frozenset(
    {
        Formato.FLUXOGRAMA_NUMERADO,
        Formato.LINHA_DO_TEMPO,
        Formato.MAPA_MENTAL,
        Formato.MAPA_DE_CONCEITOS,
    }
)

COMBINACOES_VALIDAS: Mapping[Formato, frozenset[Conteudo]] = {
    **{formato: frozenset(Conteudo) for formato in _DIAGRAMAS},
    Formato.FOTO_REAL: frozenset({Conteudo.CONCRETO}),
    Formato.ESQUEMA_DE_APOIO: frozenset({Conteudo.NEUTRO}),
}

FORMATOS_DE_DEMANDA: tuple[Formato, ...] = tuple(
    f for f in Formato if f is not Formato.ESQUEMA_DE_APOIO
)

# Formatos da vaga mínima de acompanhamento: os de demanda que aceitam conteúdo neutro
FORMATOS_VAGA_MINIMA: tuple[Formato, ...] = tuple(
    f for f in FORMATOS_DE_DEMANDA if Conteudo.NEUTRO in COMBINACOES_VALIDAS[f]
)


def combinacao_valida(formato: Formato, conteudo: Conteudo) -> bool:
    return conteudo in COMBINACOES_VALIDAS[formato]


@dataclass(frozen=True)
class CriterioVisual:
    # None aceita qualquer valor do atributo; conjunto vazio não é aceito
    formatos: frozenset[Formato] | None = None
    conteudos: frozenset[Conteudo] | None = None

    def __post_init__(self) -> None:
        if self.formatos is not None:
            object.__setattr__(self, "formatos", frozenset(self.formatos))
            if not all(isinstance(f, Formato) for f in self.formatos):
                raise ValueError("Os formatos do critério precisam ser Formato.")
            # Vazio seria serializado igual a None, com sentido oposto, e o hash não veria a troca
            if not self.formatos:
                raise ValueError("Os formatos do critério não podem ser vazios; use None.")
        if self.conteudos is not None:
            object.__setattr__(self, "conteudos", frozenset(self.conteudos))
            if not all(isinstance(c, Conteudo) for c in self.conteudos):
                raise ValueError("Os conteúdos do critério precisam ser Conteudo.")
            if not self.conteudos:
                raise ValueError("Os conteúdos do critério não podem ser vazios; use None.")

    def atende(self, formato: Formato, conteudo: Conteudo) -> bool:
        if self.formatos is not None and formato not in self.formatos:
            return False
        return self.conteudos is None or conteudo in self.conteudos


@dataclass(frozen=True)
class DemandaVisual:
    integral: tuple[CriterioVisual, ...]
    parcial: tuple[CriterioVisual, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "integral", tuple(self.integral))
        object.__setattr__(self, "parcial", tuple(self.parcial))
        if not all(isinstance(c, CriterioVisual) for c in (*self.integral, *self.parcial)):
            raise ValueError("Os critérios da demanda visual precisam ser CriterioVisual.")

    def avaliar(self, formato: Formato, conteudo: Conteudo) -> Atendimento:
        if not combinacao_valida(formato, conteudo) or formato is Formato.ESQUEMA_DE_APOIO:
            return Atendimento.NENHUM
        if any(c.atende(formato, conteudo) for c in self.integral):
            return Atendimento.INTEGRAL
        if any(c.atende(formato, conteudo) for c in self.parcial):
            return Atendimento.PARCIAL
        return Atendimento.NENHUM


def avaliar_atendimento(
    demanda: DemandaVisual, formatos: Iterable[Formato], conteudo: Conteudo
) -> Atendimento:
    """Resultado de uma especificação para a demanda, segundo o catálogo"""
    # Com vários formatos aceitos vale o pior, porque qualquer um deles pode ser o escolhido
    resultados = [demanda.avaliar(f, conteudo) for f in formatos]
    if not resultados:
        return Atendimento.NENHUM
    return min(resultados, key=ordem_atendimento)


@dataclass(frozen=True)
class DemandaAcompanhamento:
    acompanhamento: Acompanhamento
    abrangencia: Abrangencia

    def __post_init__(self) -> None:
        if self.acompanhamento is Acompanhamento.NENHUM:
            raise ValueError("Demanda de acompanhamento precisa de um acompanhamento.")


@dataclass(frozen=True)
class FaixaQuantidade:
    minimo: int
    maximo: int

    def __post_init__(self) -> None:
        for valor in (self.minimo, self.maximo):
            if isinstance(valor, bool) or not isinstance(valor, int) or valor < 0:
                raise ValueError("A faixa de quantidade usa inteiros não negativos.")
        if self.minimo > self.maximo:
            raise ValueError("O mínimo da faixa não pode passar do máximo.")


@dataclass(frozen=True)
class RevisaoRegra:
    data: date
    # Papel de quem decidiu, sem nome de pessoa
    instancia: str
    decisao: DecisaoRevisao
    referencia: str
    hash_conteudo: str
    observacao: str | None = None

    def __post_init__(self) -> None:
        if not self.instancia.strip() or not self.referencia.strip():
            raise ValueError("A revisão precisa da instância e da referência da decisão.")


_NIVEL_POR_INTENSIDADE: Mapping[Intensidade, NivelRegra] = {
    Intensidade.MODERADA: NivelRegra.PREFERENCIA,
    Intensidade.FORTE: NivelRegra.EXIGENCIA,
}


@dataclass(frozen=True)
class Regra:
    dimensao: Dimensao
    lado: Lado
    intensidade: Intensidade
    instrucao: str
    origem: OrigemRegra
    demanda_visual: DemandaVisual | None = None
    demanda_acompanhamento: DemandaAcompanhamento | None = None
    faixa_quantidade: FaixaQuantidade | None = None
    status: StatusRegra = StatusRegra.PROPOSTA
    revisao: RevisaoRegra | None = None

    def __post_init__(self) -> None:
        if self.intensidade not in _NIVEL_POR_INTENSIDADE:
            raise ValueError("Dimensão equilibrada não gera regra.")
        if dimensao_do_lado(self.lado) is not self.dimensao:
            raise ValueError("O lado não pertence à dimensão da regra.")
        if not self.instrucao.strip():
            raise ValueError("A regra precisa de uma instrução.")
        self._validar_componentes()
        self._validar_revisao()

    def _validar_componentes(self) -> None:
        visual = self.dimensao in (Dimensao.PERCEPCAO, Dimensao.COMPREENSAO)
        if (self.demanda_visual is not None) != visual:
            raise ValueError("Só Percepção e Compreensão têm demanda visual.")
        processamento = self.dimensao is Dimensao.ESTILO_PROCESSAMENTO
        if (self.demanda_acompanhamento is not None) != processamento:
            raise ValueError("Só o estilo de processamento tem demanda de acompanhamento.")
        entrada = self.dimensao is Dimensao.ENTRADA
        if (self.faixa_quantidade is not None) != entrada:
            raise ValueError("Só a Entrada define faixa de quantidade.")

    def _validar_revisao(self) -> None:
        revisada = self.status is StatusRegra.REVISADA
        if revisada != (self.revisao is not None):
            raise ValueError("Regra revisada precisa de revisão registrada, e vice-versa.")
        # Qualquer mudança depois da revisão exige uma revisão nova
        if self.revisao is not None and self.revisao.hash_conteudo != hash_conteudo(self):
            raise ValueError(f"O conteúdo da regra {self.id} mudou depois da revisão.")

    @property
    def id(self) -> str:
        return f"{self.dimensao.value}.{self.lado.value.lower()}.{self.intensidade.value}"

    @property
    def nivel(self) -> NivelRegra:
        return _NIVEL_POR_INTENSIDADE[self.intensidade]


def _criterio_para_dados(criterio: CriterioVisual) -> dict[str, Any]:
    return {
        "formatos": sorted(f.value for f in criterio.formatos) if criterio.formatos else None,
        "conteudos": sorted(c.value for c in criterio.conteudos) if criterio.conteudos else None,
    }


def _conteudo_da_regra(regra: Regra) -> dict[str, Any]:
    demanda = regra.demanda_visual
    acompanhamento = regra.demanda_acompanhamento
    faixa = regra.faixa_quantidade
    return {
        "id": regra.id,
        "nivel": regra.nivel.value,
        "instrucao": regra.instrucao,
        "origem": regra.origem.value,
        "demanda_visual": None
        if demanda is None
        else {
            "integral": [_criterio_para_dados(c) for c in demanda.integral],
            "parcial": [_criterio_para_dados(c) for c in demanda.parcial],
        },
        "demanda_acompanhamento": None
        if acompanhamento is None
        else {
            "acompanhamento": acompanhamento.acompanhamento.value,
            "abrangencia": acompanhamento.abrangencia.value,
        },
        "faixa_quantidade": None if faixa is None else [faixa.minimo, faixa.maximo],
    }


def _sha256(dados: Any) -> str:
    texto = json.dumps(dados, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(texto.encode("utf-8")).hexdigest()


def hash_conteudo(regra: Regra) -> str:
    """Hash do que a regra exige, sem status nem revisão"""
    return _sha256(_conteudo_da_regra(regra))


@dataclass(frozen=True)
class Catalogo:
    versao: str
    status: str
    regras: tuple[Regra, ...]
    faixa_entrada_equilibrada: FaixaQuantidade

    def __post_init__(self) -> None:
        chaves = [(r.lado, r.intensidade) for r in self.regras]
        if len(chaves) != len(set(chaves)):
            raise ValueError("O catálogo tem mais de uma regra para o mesmo lado e intensidade.")

    def regra_para(self, lado: Lado, intensidade: Intensidade) -> Regra | None:
        for regra in self.regras:
            if regra.lado is lado and regra.intensidade is intensidade:
                return regra
        return None


def hash_catalogo(catalogo: Catalogo) -> str:
    """Hash de tudo que muda o resultado de um plano, para travar a versão das regras"""
    return _sha256(
        {
            "regras": sorted(
                (_conteudo_da_regra(r) for r in catalogo.regras), key=lambda d: str(d["id"])
            ),
            "faixa_entrada_equilibrada": [
                catalogo.faixa_entrada_equilibrada.minimo,
                catalogo.faixa_entrada_equilibrada.maximo,
            ],
            "combinacoes_validas": {
                f.value: sorted(c.value for c in conteudos)
                for f, conteudos in COMBINACOES_VALIDAS.items()
            },
        }
    )


_QUALQUER_DIAGRAMA = _DIAGRAMAS

_DEMANDA_SEQUENCIAL = DemandaVisual(
    integral=(
        CriterioVisual(formatos=frozenset({Formato.FLUXOGRAMA_NUMERADO, Formato.LINHA_DO_TEMPO})),
    ),
)
_DEMANDA_GLOBAL = DemandaVisual(
    integral=(CriterioVisual(formatos=frozenset({Formato.MAPA_MENTAL})),),
    parcial=(CriterioVisual(formatos=frozenset({Formato.MAPA_DE_CONCEITOS})),),
)
_DEMANDA_SENSORIAL = DemandaVisual(
    integral=(
        CriterioVisual(
            formatos=frozenset({Formato.FOTO_REAL}), conteudos=frozenset({Conteudo.CONCRETO})
        ),
    ),
    parcial=(
        CriterioVisual(formatos=_QUALQUER_DIAGRAMA, conteudos=frozenset({Conteudo.CONCRETO})),
    ),
)
_DEMANDA_INTUITIVO = DemandaVisual(
    integral=(
        CriterioVisual(
            formatos=frozenset({Formato.MAPA_DE_CONCEITOS}),
            conteudos=frozenset({Conteudo.CONCEITUAL}),
        ),
    ),
    parcial=(
        CriterioVisual(formatos=_QUALQUER_DIAGRAMA, conteudos=frozenset({Conteudo.CONCEITUAL})),
    ),
)

# Textos em rascunho: a moderada parte da frase atual do prompt e a forte da tabela da equipe
_REGRAS_PROPOSTAS: tuple[Regra, ...] = (
    Regra(
        Dimensao.ESTILO_PROCESSAMENTO,
        EstiloProcessamento.ATIVO,
        Intensidade.MODERADA,
        "Quando couber, inclua atividades, exercícios e perguntas para discussão.",
        OrigemRegra.PROMPT_ATUAL,
        demanda_acompanhamento=DemandaAcompanhamento(
            Acompanhamento.TAREFA, Abrangencia.ALGUM_VISUAL
        ),
    ),
    Regra(
        Dimensao.ESTILO_PROCESSAMENTO,
        EstiloProcessamento.ATIVO,
        Intensidade.FORTE,
        "Inclua atividades, exercícios e perguntas para discussão ao longo do material e "
        "associe uma tarefa a cada recurso visual.",
        OrigemRegra.TABELA_DA_EQUIPE,
        demanda_acompanhamento=DemandaAcompanhamento(
            Acompanhamento.TAREFA, Abrangencia.TODOS_OS_VISUAIS
        ),
    ),
    Regra(
        Dimensao.ESTILO_PROCESSAMENTO,
        EstiloProcessamento.REFLEXIVO,
        Intensidade.MODERADA,
        "Quando couber, inclua pausas para reflexão e sínteses.",
        OrigemRegra.PROMPT_ATUAL,
        demanda_acompanhamento=DemandaAcompanhamento(
            Acompanhamento.ANOTACOES_E_PERGUNTA, Abrangencia.ALGUM_VISUAL
        ),
    ),
    Regra(
        Dimensao.ESTILO_PROCESSAMENTO,
        EstiloProcessamento.REFLEXIVO,
        Intensidade.FORTE,
        "Inclua pausas para reflexão e sínteses ao fim de cada seção e acompanhe cada recurso "
        "visual de anotações e de uma pergunta.",
        OrigemRegra.TABELA_DA_EQUIPE,
        demanda_acompanhamento=DemandaAcompanhamento(
            Acompanhamento.ANOTACOES_E_PERGUNTA, Abrangencia.TODOS_OS_VISUAIS
        ),
    ),
    Regra(
        Dimensao.PERCEPCAO,
        Percepcao.SENSORIAL,
        Intensidade.MODERADA,
        "Quando couber, comece por fatos, procedimentos e exemplos concretos.",
        OrigemRegra.PROMPT_ATUAL,
        demanda_visual=_DEMANDA_SENSORIAL,
    ),
    Regra(
        Dimensao.PERCEPCAO,
        Percepcao.SENSORIAL,
        Intensidade.FORTE,
        "Comece cada tópico por fatos, procedimentos e exemplos concretos e use recursos "
        "visuais com exemplos reais.",
        OrigemRegra.TABELA_DA_EQUIPE,
        demanda_visual=_DEMANDA_SENSORIAL,
    ),
    Regra(
        Dimensao.PERCEPCAO,
        Percepcao.INTUITIVO,
        Intensidade.MODERADA,
        "Quando couber, destaque princípios, padrões e relações conceituais.",
        OrigemRegra.PROMPT_ATUAL,
        demanda_visual=_DEMANDA_INTUITIVO,
    ),
    Regra(
        Dimensao.PERCEPCAO,
        Percepcao.INTUITIVO,
        Intensidade.FORTE,
        "Destaque princípios, padrões e relações conceituais e organize os conceitos em um "
        "diagrama de relações.",
        OrigemRegra.TABELA_DA_EQUIPE,
        demanda_visual=_DEMANDA_INTUITIVO,
    ),
    Regra(
        Dimensao.ENTRADA,
        Entrada.VISUAL,
        Intensidade.MODERADA,
        "Quando couber, use tabelas, listas e esquemas organizados em texto.",
        OrigemRegra.PROMPT_ATUAL,
        faixa_quantidade=FaixaQuantidade(2, 3),
    ),
    Regra(
        Dimensao.ENTRADA,
        Entrada.VISUAL,
        Intensidade.FORTE,
        "Use tabelas, listas e esquemas organizados em texto, apoiados por recursos visuais.",
        OrigemRegra.TABELA_DA_EQUIPE,
        faixa_quantidade=FaixaQuantidade(3, 5),
    ),
    Regra(
        Dimensao.ENTRADA,
        Entrada.VERBAL,
        Intensidade.MODERADA,
        "Quando couber, use explicações escritas detalhadas.",
        OrigemRegra.PROMPT_ATUAL,
        faixa_quantidade=FaixaQuantidade(1, 1),
    ),
    Regra(
        Dimensao.ENTRADA,
        Entrada.VERBAL,
        Intensidade.FORTE,
        "Use explicações escritas detalhadas e analogias, com no máximo um recurso visual.",
        OrigemRegra.TABELA_DA_EQUIPE,
        faixa_quantidade=FaixaQuantidade(0, 1),
    ),
    Regra(
        Dimensao.COMPREENSAO,
        Compreensao.SEQUENCIAL,
        Intensidade.MODERADA,
        "Quando couber, apresente os passos em ordem lógica.",
        OrigemRegra.PROMPT_ATUAL,
        demanda_visual=_DEMANDA_SEQUENCIAL,
    ),
    Regra(
        Dimensao.COMPREENSAO,
        Compreensao.SEQUENCIAL,
        Intensidade.FORTE,
        "Apresente o conteúdo em passos numerados e em ordem lógica.",
        OrigemRegra.TABELA_DA_EQUIPE,
        demanda_visual=_DEMANDA_SEQUENCIAL,
    ),
    Regra(
        Dimensao.COMPREENSAO,
        Compreensao.GLOBAL,
        Intensidade.MODERADA,
        "Quando couber, comece pela visão geral e pelo objetivo e conecte cada parte ao todo.",
        OrigemRegra.PROMPT_ATUAL,
        demanda_visual=_DEMANDA_GLOBAL,
    ),
    Regra(
        Dimensao.COMPREENSAO,
        Compreensao.GLOBAL,
        Intensidade.FORTE,
        "Comece pela visão geral e pelo objetivo e conecte explicitamente cada parte ao todo.",
        OrigemRegra.TABELA_DA_EQUIPE,
        demanda_visual=_DEMANDA_GLOBAL,
    ),
)

CATALOGO = Catalogo(
    versao=VERSAO_REGRAS,
    status=STATUS_CATALOGO,
    regras=_REGRAS_PROPOSTAS,
    faixa_entrada_equilibrada=FaixaQuantidade(1, 2),
)
