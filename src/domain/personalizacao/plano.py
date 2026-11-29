"""Plano de personalização montado a partir do perfil e do catálogo de regras"""

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from functools import cache, lru_cache
from itertools import product
from types import MappingProxyType
from typing import Any

from domain.perfil.perfil import Perfil
from domain.personalizacao.intensidade import Intensidade, PreferenciaDimensao
from domain.personalizacao.regras import (
    CATALOGO,
    FORMATOS_DE_DEMANDA,
    FORMATOS_VAGA_MINIMA,
    ORDEM_DIMENSOES,
    Abrangencia,
    Acompanhamento,
    Atendimento,
    Catalogo,
    Conteudo,
    DemandaVisual,
    Dimensao,
    FaixaQuantidade,
    Formato,
    Regra,
    avaliar_atendimento,
    combinacao_valida,
    dimensao_do_lado,
    ordem_atendimento,
)

NATUREZA_PLANEJADA = "PLANEJADO"

_ORDEM_FORMATOS: tuple[Formato, ...] = tuple(Formato)


class ModoPlano(StrEnum):
    PONTUACAO = "PONTUACAO"
    LEGADO = "LEGADO"


class PapelVisual(StrEnum):
    DEMANDA = "DEMANDA"
    APOIO = "APOIO"


class SituacaoAtendimento(StrEnum):
    """Situação de um atendimento planejado, nunca a confirmação de que o material o contém"""

    DEFINIDO = "DEFINIDO"
    # Vale em qualquer alternativa válida, desde que a vaga pendente seja preenchida
    GARANTIDO_PELAS_ALTERNATIVAS = "GARANTIDO_PELAS_ALTERNATIVAS"
    DEPENDE_DO_CONFLITO = "DEPENDE_DO_CONFLITO"


class MotivoAtendimento(StrEnum):
    LIMITE_OPERACIONAL = "LIMITE_OPERACIONAL"
    QUANTIDADE_DESEJADA = "QUANTIDADE_DESEJADA"
    CONFLITO_NAO_RESOLVIDO = "CONFLITO_NAO_RESOLVIDO"
    COMPOSICAO_PARCIAL = "COMPOSICAO_PARCIAL"
    SEM_COMBINACAO_COMPATIVEL = "SEM_COMBINACAO_COMPATIVEL"


class CausaConflito(StrEnum):
    QUANTIDADE_DESEJADA = "QUANTIDADE_DESEJADA"
    LIMITE_OPERACIONAL = "LIMITE_OPERACIONAL"


class StatusConflito(StrEnum):
    NAO_RESOLVIDO = "NAO_RESOLVIDO"


def _valor(item: StrEnum | None) -> str | None:
    return None if item is None else item.value


def _ordenar_formatos(formatos: Sequence[Formato]) -> tuple[Formato, ...]:
    return tuple(sorted(set(formatos), key=_ORDEM_FORMATOS.index))


@dataclass(frozen=True)
class AtribuicaoDemanda:
    demanda_id: str
    nivel: Atendimento

    def __post_init__(self) -> None:
        if self.nivel is Atendimento.NENHUM:
            raise ValueError("Atribuição só registra atendimento integral ou parcial.")

    def para_registro(self) -> dict[str, Any]:
        return {"demanda_id": self.demanda_id, "nivel": self.nivel.value}


@dataclass(frozen=True)
class EspecificacaoVisual:
    formatos: tuple[Formato, ...]
    conteudo: Conteudo
    acompanhamento_exigido: Acompanhamento
    papel: PapelVisual
    # Demandas que a especificação atende segundo o catálogo, com o nível alcançado
    demandas_atribuidas: tuple[AtribuicaoDemanda, ...]

    def __post_init__(self) -> None:
        object.__setattr__(self, "formatos", tuple(self.formatos))
        object.__setattr__(self, "demandas_atribuidas", tuple(self.demandas_atribuidas))
        if not self.formatos or self.formatos != _ordenar_formatos(self.formatos):
            raise ValueError("Formatos precisam ser únicos e estar na ordem do catálogo.")
        if not all(combinacao_valida(f, self.conteudo) for f in self.formatos):
            raise ValueError("Formato e conteúdo formam uma combinação inválida.")
        ids = [a.demanda_id for a in self.demandas_atribuidas]
        if ids != sorted(set(ids)):
            raise ValueError("Atribuições precisam ser únicas e estar na ordem dos ids.")
        if self.papel is PapelVisual.APOIO:
            apoio_valido = (
                self.formatos == (Formato.ESQUEMA_DE_APOIO,)
                and self.conteudo is Conteudo.NEUTRO
                and not self.demandas_atribuidas
            )
            if not apoio_valido:
                raise ValueError("O apoio é sempre um esquema neutro sem atribuições.")
        elif Formato.ESQUEMA_DE_APOIO in self.formatos:
            raise ValueError("Visual de demanda não usa o esquema de apoio.")

    def chave(self) -> tuple[Any, ...]:
        return (
            self.papel is PapelVisual.APOIO,
            tuple(a.demanda_id for a in self.demandas_atribuidas),
            tuple(_ORDEM_FORMATOS.index(f) for f in self.formatos),
            self.conteudo.value,
            self.acompanhamento_exigido.value,
            tuple(a.nivel.value for a in self.demandas_atribuidas),
        )

    def para_registro(self) -> dict[str, Any]:
        return {
            "formatos": [f.value for f in self.formatos],
            "conteudo": self.conteudo.value,
            "acompanhamento_exigido": self.acompanhamento_exigido.value,
            "papel": self.papel.value,
            "demandas_atribuidas": [a.para_registro() for a in self.demandas_atribuidas],
        }


def _ordenar(especificacoes: Sequence[EspecificacaoVisual]) -> tuple[EspecificacaoVisual, ...]:
    return tuple(sorted(especificacoes, key=EspecificacaoVisual.chave))


def _consenso(grupos: Sequence[Sequence[EspecificacaoVisual]]) -> Counter[EspecificacaoVisual]:
    """Especificações presentes em todos os grupos, contadas como multiconjunto"""
    if not grupos:
        return Counter()
    comum = Counter(grupos[0])
    for grupo in grupos[1:]:
        comum &= Counter(grupo)
    return comum


def _validar_cenarios(grupos: Sequence[Sequence[EspecificacaoVisual]], nome: str) -> None:
    # Cenários pendentes precisam ser distintos e sem especificação comum a todos
    if len({_ordenar(g) for g in grupos}) != len(grupos):
        raise ValueError(f"{nome} repetidas não são permitidas.")
    if _consenso(grupos):
        raise ValueError(f"{nome} compartilham especificações que seriam consenso.")


@dataclass(frozen=True)
class RequisitoAcompanhamento:
    demanda_id: str
    acompanhamento: Acompanhamento
    abrangencia: Abrangencia

    def para_registro(self) -> dict[str, Any]:
        return {
            "demanda_id": self.demanda_id,
            "acompanhamento": self.acompanhamento.value,
            "abrangencia": self.abrangencia.value,
        }


Resultado = tuple[tuple[str, Atendimento], ...]


def _resultado_para_registro(resultado: Resultado) -> dict[str, str]:
    return {demanda_id: atendimento.value for demanda_id, atendimento in resultado}


def _normalizar_resultado(resultado: Resultado) -> Resultado:
    return tuple((demanda_id, atendimento) for demanda_id, atendimento in resultado)


@dataclass(frozen=True)
class Alternativa:
    """Um cenário possível para as vagas pendentes"""

    especificacoes: tuple[EspecificacaoVisual, ...]
    # Resultado do cenário completo, consenso incluído, e não só das especificações daqui
    resultado: Resultado

    def __post_init__(self) -> None:
        object.__setattr__(self, "especificacoes", tuple(self.especificacoes))
        object.__setattr__(self, "resultado", _normalizar_resultado(self.resultado))

    def resultado_de(self, demanda_id: str) -> Atendimento:
        return dict(self.resultado)[demanda_id]

    def para_registro(self) -> dict[str, Any]:
        return {
            "especificacoes": [e.para_registro() for e in self.especificacoes],
            "resultado": _resultado_para_registro(self.resultado),
        }


@dataclass(frozen=True)
class Conflito:
    causa: CausaConflito
    vagas: int
    demandas: tuple[str, ...]
    alternativas: tuple[Alternativa, ...]
    status: StatusConflito = StatusConflito.NAO_RESOLVIDO
    # Nenhum critério de desempate foi aprovado, então o conflito fica registrado como está
    criterio: None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "demandas", tuple(self.demandas))
        object.__setattr__(self, "alternativas", tuple(self.alternativas))
        if self.vagas < 1 or len(self.alternativas) < 2:
            raise ValueError("Conflito precisa de vaga e de pelo menos duas alternativas.")
        if any(len(a.especificacoes) != self.vagas for a in self.alternativas):
            raise ValueError("Toda alternativa do conflito ocupa as mesmas vagas.")
        if not self.demandas or list(self.demandas) != sorted(set(self.demandas)):
            raise ValueError("Demandas do conflito precisam ser únicas e na ordem dos ids.")
        avaliadas = {tuple(i for i, _ in a.resultado) for a in self.alternativas}
        if len(avaliadas) != 1:
            raise ValueError("Toda alternativa do conflito avalia as mesmas demandas.")
        if not set(self.demandas) <= set(next(iter(avaliadas))):
            raise ValueError("Demanda declarada no conflito sem avaliação nas alternativas.")
        # O resultado cobre o cenário completo, mas só as demandas que variam são declaradas
        variaveis = {
            i
            for i, _ in self.alternativas[0].resultado
            if len({a.resultado_de(i) for a in self.alternativas}) > 1
        }
        if set(self.demandas) != variaveis:
            raise ValueError("Demandas do conflito precisam ser exatamente as que variam.")
        _validar_cenarios([a.especificacoes for a in self.alternativas], "Alternativas")
        if len(_nao_dominadas(self.alternativas)) != len(self.alternativas):
            raise ValueError("Alternativa dominada não pode ficar no conflito.")

    def para_registro(self) -> dict[str, Any]:
        return {
            "status": self.status.value,
            "criterio": self.criterio,
            "causa": self.causa.value,
            "vagas": self.vagas,
            "demandas": list(self.demandas),
            "alternativas": [a.para_registro() for a in self.alternativas],
        }


@dataclass(frozen=True)
class OpcoesEquivalentes:
    vagas: int
    # Como em Alternativa, é o resultado do cenário completo, consenso incluído
    resultado: Resultado
    opcoes: tuple[tuple[EspecificacaoVisual, ...], ...]

    def __post_init__(self) -> None:
        object.__setattr__(self, "resultado", _normalizar_resultado(self.resultado))
        object.__setattr__(self, "opcoes", tuple(tuple(opcao) for opcao in self.opcoes))
        if self.vagas < 1 or len(self.opcoes) < 2:
            raise ValueError("Opções equivalentes precisam de vaga e de pelo menos duas opções.")
        if any(len(o) != self.vagas for o in self.opcoes):
            raise ValueError("Toda opção equivalente ocupa as mesmas vagas.")
        _validar_cenarios(self.opcoes, "Opções equivalentes")

    def para_registro(self) -> dict[str, Any]:
        return {
            "vagas": self.vagas,
            "resultado": _resultado_para_registro(self.resultado),
            "opcoes": [[e.para_registro() for e in opcao] for opcao in self.opcoes],
        }


@dataclass(frozen=True)
class AtendimentoDemanda:
    demanda_id: str
    situacao: SituacaoAtendimento
    resultado: Atendimento | None = None
    melhor: Atendimento | None = None
    pior: Atendimento | None = None
    motivo: MotivoAtendimento | None = None

    def __post_init__(self) -> None:
        if self.situacao is SituacaoAtendimento.DEPENDE_DO_CONFLITO:
            valido = (
                self.resultado is None
                and self.melhor is not None
                and self.pior is not None
                and ordem_atendimento(self.melhor) > ordem_atendimento(self.pior)
                and self.motivo is MotivoAtendimento.CONFLITO_NAO_RESOLVIDO
            )
        else:
            valido = (
                self.resultado is not None
                and self.melhor is None
                and self.pior is None
                and (self.motivo is None) == (self.resultado is Atendimento.INTEGRAL)
                and self.motivo is not MotivoAtendimento.CONFLITO_NAO_RESOLVIDO
            )
        if not valido:
            raise ValueError(f"Atendimento inconsistente para {self.demanda_id}.")

    def para_registro(self) -> dict[str, Any]:
        return {
            "demanda_id": self.demanda_id,
            "situacao": self.situacao.value,
            "resultado": _valor(self.resultado),
            "melhor": _valor(self.melhor),
            "pior": _valor(self.pior),
            "motivo": _valor(self.motivo),
        }


@dataclass(frozen=True)
class AtendimentoQuantidade:
    regra_id: str
    resultado: Atendimento
    motivo: MotivoAtendimento | None = None

    def __post_init__(self) -> None:
        if (self.motivo is None) != (self.resultado is Atendimento.INTEGRAL):
            raise ValueError("Atendimento de quantidade não integral precisa de motivo.")

    def para_registro(self) -> dict[str, Any]:
        return {
            "regra_id": self.regra_id,
            "resultado": self.resultado.value,
            "motivo": _valor(self.motivo),
        }


def _validar_limite(limite_operacional: int) -> None:
    if (
        isinstance(limite_operacional, bool)
        or not isinstance(limite_operacional, int)
        or limite_operacional < 0
    ):
        raise ValueError("O limite operacional é um inteiro não negativo.")


def _derivar_permitida(
    desejada: FaixaQuantidade, limite_operacional: int
) -> tuple[FaixaQuantidade, bool, int]:
    permitida = FaixaQuantidade(
        min(desejada.minimo, limite_operacional), min(desejada.maximo, limite_operacional)
    )
    restrito = limite_operacional < desejada.maximo
    deficit = max(0, desejada.minimo - limite_operacional)
    return permitida, restrito, deficit


def _atendimento_da_entrada(
    desejada: FaixaQuantidade, limite_operacional: int
) -> tuple[Atendimento, MotivoAtendimento | None]:
    if desejada.minimo == 0 or limite_operacional >= desejada.minimo:
        return Atendimento.INTEGRAL, None
    resultado = Atendimento.PARCIAL if limite_operacional > 0 else Atendimento.NENHUM
    return resultado, MotivoAtendimento.LIMITE_OPERACIONAL


@dataclass(frozen=True)
class QuantidadeVisuais:
    desejada: FaixaQuantidade
    limite_operacional: int
    permitida: FaixaQuantidade
    restrito_pelo_limite: bool
    deficit: int
    atendimento: AtendimentoQuantidade | None

    def __post_init__(self) -> None:
        _validar_limite(self.limite_operacional)
        derivado = _derivar_permitida(self.desejada, self.limite_operacional)
        if (self.permitida, self.restrito_pelo_limite, self.deficit) != derivado:
            raise ValueError("Quantidade permitida inconsistente com a desejada e o limite.")
        if self.atendimento is not None:
            esperado = _atendimento_da_entrada(self.desejada, self.limite_operacional)
            if (self.atendimento.resultado, self.atendimento.motivo) != esperado:
                raise ValueError("Atendimento da Entrada inconsistente com a desejada e o limite.")

    def para_registro(self) -> dict[str, Any]:
        return {
            "desejada": _faixa_para_registro(self.desejada),
            "limite_operacional": self.limite_operacional,
            "permitida": _faixa_para_registro(self.permitida),
            "restrito_pelo_limite": self.restrito_pelo_limite,
            "deficit": self.deficit,
            "atendimento": None if self.atendimento is None else self.atendimento.para_registro(),
        }


def _faixa_para_registro(faixa: FaixaQuantidade) -> dict[str, int]:
    return {"minimo": faixa.minimo, "maximo": faixa.maximo}


def _acompanhamento_global(requisitos: Sequence[RequisitoAcompanhamento]) -> Acompanhamento:
    for requisito in requisitos:
        if requisito.abrangencia is Abrangencia.TODOS_OS_VISUAIS:
            return requisito.acompanhamento
    return Acompanhamento.NENHUM


_COLECOES_DO_PLANO = (
    "regras",
    "requisitos_acompanhamento",
    "visuais",
    "conflitos",
    "opcoes_equivalentes",
    "atendimentos",
)


@dataclass(frozen=True)
class PlanoDePersonalizacao:
    versao_regras: str
    status_catalogo: str
    modo: ModoPlano
    regras: tuple[Regra, ...] | None
    quantidade: QuantidadeVisuais | None
    requisitos_acompanhamento: tuple[RequisitoAcompanhamento, ...] | None
    visuais: tuple[EspecificacaoVisual, ...] | None
    vagas_em_conflito: int | None
    conflitos: tuple[Conflito, ...] | None
    opcoes_equivalentes: tuple[OpcoesEquivalentes, ...] | None
    atendimentos: tuple[AtendimentoDemanda, ...] | None

    def __post_init__(self) -> None:
        for nome in _COLECOES_DO_PLANO:
            valor = getattr(self, nome)
            if valor is not None:
                object.__setattr__(self, nome, tuple(valor))
        campos = (
            self.regras,
            self.quantidade,
            self.requisitos_acompanhamento,
            self.visuais,
            self.vagas_em_conflito,
            self.conflitos,
            self.opcoes_equivalentes,
            self.atendimentos,
        )
        # null quer dizer que o plano não decidiu, o que só acontece, e sempre, no modo legado
        if self.modo is ModoPlano.LEGADO:
            if any(c is not None for c in campos):
                raise ValueError("Plano legado não tem decisões do catálogo.")
            return
        if any(c is None for c in campos):
            raise ValueError("Plano por pontuação precisa de todas as decisões.")
        self._validar_pontuacao()

    def _validar_pontuacao(self) -> None:
        quantidade = self.quantidade
        visuais = self.visuais or ()
        conflitos = self.conflitos or ()
        opcoes = self.opcoes_equivalentes or ()
        if quantidade is None:
            raise ValueError("Plano por pontuação precisa da quantidade.")
        if len(conflitos) > 1 or len(opcoes) > 1 or (conflitos and opcoes):
            raise ValueError("O plano tem no máximo um grupo pendente, conflito ou equivalência.")
        if self.vagas_em_conflito != sum(c.vagas for c in conflitos):
            raise ValueError("Vagas em conflito não batem com o conflito registrado.")
        total = self.total_de_vagas()
        permitida = quantidade.permitida
        if not permitida.minimo <= total <= permitida.maximo:
            raise ValueError("O total de visuais sai da quantidade permitida.")
        exigido = _acompanhamento_global(self.requisitos_acompanhamento or ())
        if any(e.acompanhamento_exigido is not exigido for e in self.todas_as_especificacoes()):
            raise ValueError("Acompanhamento das especificações diverge dos requisitos.")
        vagas_minimas = sum(
            1 for e in visuais if e.papel is PapelVisual.DEMANDA and not e.demandas_atribuidas
        )
        if vagas_minimas > 1:
            raise ValueError("O plano tem no máximo uma vaga mínima de acompanhamento.")
        apoios = sum(1 for e in visuais if e.papel is PapelVisual.APOIO)
        if apoios != max(0, permitida.minimo - (total - apoios)):
            raise ValueError("O apoio só completa o mínimo permitido.")
        self._validar_coerencia(quantidade, visuais, conflitos, opcoes, vagas_minimas)

    def _validar_coerencia(
        self,
        quantidade: QuantidadeVisuais,
        visuais: tuple[EspecificacaoVisual, ...],
        conflitos: tuple[Conflito, ...],
        opcoes: tuple[OpcoesEquivalentes, ...],
        vagas_minimas: int,
    ) -> None:
        """Invariantes que saem dos próprios dados do plano, sem refazer a seleção"""
        regras = self.regras or ()
        demandas = [(r.id, r.demanda_visual) for r in regras if r.demanda_visual is not None]
        entrada = [r for r in regras if r.faixa_quantidade is not None]
        if entrada:
            da_entrada = quantidade.atendimento
            if quantidade.desejada != entrada[0].faixa_quantidade or (
                da_entrada is None or da_entrada.regra_id != entrada[0].id
            ):
                raise ValueError("Quantidade desejada diverge da regra de Entrada.")
        elif quantidade.atendimento is not None:
            raise ValueError("Sem regra de Entrada não há atendimento de quantidade.")
        esperados = tuple(
            RequisitoAcompanhamento(
                r.id, r.demanda_acompanhamento.acompanhamento, r.demanda_acompanhamento.abrangencia
            )
            for r in regras
            if r.demanda_acompanhamento is not None
        )
        if self.requisitos_acompanhamento != esperados:
            raise ValueError("Requisitos de acompanhamento divergem das regras.")
        if vagas_minimas and (demandas or not esperados):
            raise ValueError("Vaga mínima só existe com requisito e sem demanda visual.")
        if conflitos and conflitos[0].causa is not _causa_do_conflito(quantidade):
            raise ValueError("Causa do conflito diverge do limite e da quantidade desejada.")

        adotados = tuple(e for e in visuais if e.papel is PapelVisual.DEMANDA)
        cenarios = [a.resultado for c in conflitos for a in c.alternativas]
        cenarios += [g.resultado for g in opcoes]
        # Ausência num cenário não pode passar por resultado igual ao da base
        atribuiveis = tuple(sorted(i for i, d in demandas if _niveis_possiveis(d)))
        if any(tuple(i for i, _ in r) != atribuiveis for r in cenarios):
            raise ValueError("Cenário pendente precisa avaliar todas as demandas atribuíveis.")
        # Resultado de cada cenário pendente, reavaliado sobre os visuais adotados mais os dele
        pendencias = [list(a.especificacoes) for c in conflitos for a in c.alternativas]
        pendencias += [list(o) for g in opcoes for o in g.opcoes]
        for especificacoes, resultado in zip(
            pendencias,
            [a.resultado for c in conflitos for a in c.alternativas]
            + [g.resultado for g in opcoes for _ in g.opcoes],
            strict=True,
        ):
            reavaliado = dict(_resultado((*adotados, *especificacoes), demandas))
            if any(reavaliado.get(i) is not r for i, r in resultado):
                raise ValueError("Resultado de cenário pendente diverge do catálogo.")
        for especificacao in self.todas_as_especificacoes():
            derivadas = _atribuicoes(especificacao.formatos, especificacao.conteudo, demandas)
            if (
                especificacao.papel is PapelVisual.DEMANDA
                and especificacao.demandas_atribuidas != derivadas
            ):
                raise ValueError("Atribuições divergem do que o catálogo diz da especificação.")

        ativas = [r.id for r in regras if r.demanda_visual or r.demanda_acompanhamento]
        atendimentos = self.atendimentos or ()
        if [a.demanda_id for a in atendimentos] != ativas:
            raise ValueError("Toda demanda ativa precisa de um atendimento, na ordem das regras.")
        pendente = bool(conflitos or opcoes)
        em_conflito = set(conflitos[0].demandas) if conflitos else set()
        base = dict(_resultado(adotados, demandas))
        for atendimento in atendimentos:
            self._validar_atendimento(
                atendimento,
                pendente,
                em_conflito,
                base,
                cenarios,
                conflitos,
                bool(adotados),
                set(atribuiveis),
            )

    @staticmethod
    def _validar_atendimento(
        atendimento: AtendimentoDemanda,
        pendente: bool,
        em_conflito: set[str],
        base: dict[str, Atendimento],
        cenarios: list[Resultado],
        conflitos: tuple[Conflito, ...],
        tem_visual_de_demanda: bool,
        atribuiveis: set[str],
    ) -> None:
        demanda_id, situacao = atendimento.demanda_id, atendimento.situacao
        if (situacao is SituacaoAtendimento.DEPENDE_DO_CONFLITO) != (demanda_id in em_conflito):
            raise ValueError(f"Só demanda do conflito depende do conflito: {demanda_id}.")
        if situacao is SituacaoAtendimento.GARANTIDO_PELAS_ALTERNATIVAS and not pendente:
            raise ValueError(f"Garantia sem vaga pendente: {demanda_id}.")
        if demanda_id not in base:
            # Requisito de acompanhamento: a condição depende só de haver visual de demanda
            if tem_visual_de_demanda:
                esperado = (SituacaoAtendimento.DEFINIDO, Atendimento.INTEGRAL)
            elif pendente:
                esperado = (SituacaoAtendimento.GARANTIDO_PELAS_ALTERNATIVAS, Atendimento.INTEGRAL)
            else:
                esperado = (SituacaoAtendimento.DEFINIDO, Atendimento.NENHUM)
            if (situacao, atendimento.resultado) != esperado:
                raise ValueError(f"Atendimento do acompanhamento incoerente: {demanda_id}.")
            return
        valores_cenario = {dict(c)[demanda_id] for c in cenarios if demanda_id in atribuiveis}
        # Tirar o id do conflito não pode esconder uma demanda que muda entre os cenários
        if len(valores_cenario) > 1 and demanda_id not in em_conflito:
            raise ValueError(
                f"Demanda que varia entre os cenários precisa estar no conflito: {demanda_id}."
            )
        if situacao is SituacaoAtendimento.DEPENDE_DO_CONFLITO:
            valores = [a.resultado_de(demanda_id) for a in conflitos[0].alternativas]
            if (atendimento.melhor, atendimento.pior) != (
                max(valores, key=ordem_atendimento),
                min(valores, key=ordem_atendimento),
            ):
                raise ValueError(f"Melhor e pior divergem das alternativas: {demanda_id}.")
        elif situacao is SituacaoAtendimento.DEFINIDO:
            if atendimento.resultado is not base[demanda_id]:
                raise ValueError(f"Resultado definido diverge dos visuais adotados: {demanda_id}.")
            # Definido só quando nenhum cenário pendente muda o resultado da base
            if valores_cenario - {base[demanda_id]}:
                raise ValueError(
                    f"Resultado definido depende dos cenários pendentes: {demanda_id}."
                )
        else:
            todos = {dict(c).get(demanda_id) for c in cenarios}
            if atendimento.resultado is base[demanda_id] or todos != {atendimento.resultado}:
                raise ValueError(f"Garantia diverge dos cenários pendentes: {demanda_id}.")

    def total_de_vagas(self) -> int:
        """Visuais adotados mais as vagas pendentes de conflito ou de opções equivalentes"""
        if self.visuais is None:
            return 0
        pendentes = sum(o.vagas for o in self.opcoes_equivalentes or ())
        return len(self.visuais) + (self.vagas_em_conflito or 0) + pendentes

    def todas_as_especificacoes(self) -> tuple[EspecificacaoVisual, ...]:
        conflitos = self.conflitos or ()
        opcoes = self.opcoes_equivalentes or ()
        pendentes = [e for c in conflitos for a in c.alternativas for e in a.especificacoes]
        equivalentes = [e for o in opcoes for op in o.opcoes for e in op]
        return (*(self.visuais or ()), *pendentes, *equivalentes)

    def para_registro(self) -> dict[str, Any]:
        def lista(itens: Sequence[Any] | None) -> list[Any] | None:
            return None if itens is None else [i.para_registro() for i in itens]

        regras = None
        if self.regras is not None:
            regras = [
                {
                    "id": r.id,
                    "nivel": r.nivel.value,
                    "status": r.status.value,
                    "origem": r.origem.value,
                }
                for r in self.regras
            ]
        return {
            "versao_regras": self.versao_regras,
            "status_catalogo": self.status_catalogo,
            "modo": self.modo.value,
            "regras": regras,
            "quantidade": None if self.quantidade is None else self.quantidade.para_registro(),
            "requisitos_acompanhamento": lista(self.requisitos_acompanhamento),
            "visuais": lista(self.visuais),
            "vagas_em_conflito": self.vagas_em_conflito,
            "conflitos": lista(self.conflitos),
            "opcoes_equivalentes": lista(self.opcoes_equivalentes),
            "atendimentos": lista(self.atendimentos),
            # Derivado do modo: o plano registra o que exige, nunca o que foi executado
            "natureza_atendimentos": NATUREZA_PLANEJADA
            if self.modo is ModoPlano.PONTUACAO
            else None,
        }


def selecionar_regras(
    preferencias: Sequence[PreferenciaDimensao], catalogo: Catalogo = CATALOGO
) -> tuple[Regra, ...]:
    """Regras dos lados do aluno, na ordem das dimensões, sem regra para dimensão equilibrada"""
    por_dimensao = {dimensao_do_lado(p.lado): p for p in preferencias}
    regras = []
    for dimensao in ORDEM_DIMENSOES:
        preferencia = por_dimensao.get(dimensao)
        if preferencia is None:
            continue
        intensidade = preferencia.intensidade
        if intensidade is None or intensidade is Intensidade.EQUILIBRADA:
            continue
        regra = catalogo.regra_para(preferencia.lado, intensidade)
        if regra is not None:
            regras.append(regra)
    return tuple(regras)


def faixa_desejada(regra_entrada: Regra | None, catalogo: Catalogo = CATALOGO) -> FaixaQuantidade:
    """Faixa da regra de Entrada, ou a da Entrada equilibrada quando não há regra"""
    if regra_entrada is None or regra_entrada.faixa_quantidade is None:
        return catalogo.faixa_entrada_equilibrada
    return regra_entrada.faixa_quantidade


def calcular_quantidade(
    desejada: FaixaQuantidade, limite_operacional: int, regra_entrada: Regra | None
) -> QuantidadeVisuais:
    """Quantidade permitida pelo limite e o atendimento da regra de Entrada, se houver"""
    _validar_limite(limite_operacional)
    permitida, restrito, deficit = _derivar_permitida(desejada, limite_operacional)
    atendimento = None
    if regra_entrada is not None:
        resultado, motivo = _atendimento_da_entrada(desejada, limite_operacional)
        atendimento = AtendimentoQuantidade(regra_entrada.id, resultado, motivo)
    return QuantidadeVisuais(
        desejada, limite_operacional, permitida, restrito, deficit, atendimento
    )


DemandaAtiva = tuple[str, DemandaVisual]

_PARES_DE_DEMANDA: tuple[tuple[Formato, Conteudo], ...] = tuple(
    (f, c) for f in FORMATOS_DE_DEMANDA for c in Conteudo if combinacao_valida(f, c)
)


@cache
def _pares_com_nivel(
    demanda: DemandaVisual, nivel: Atendimento
) -> frozenset[tuple[Formato, Conteudo]]:
    return frozenset(p for p in _PARES_DE_DEMANDA if demanda.avaliar(*p) is nivel)


def _niveis_possiveis(demanda: DemandaVisual) -> tuple[Atendimento, ...]:
    return tuple(
        nivel
        for nivel in (Atendimento.INTEGRAL, Atendimento.PARCIAL)
        if _pares_com_nivel(demanda, nivel)
    )


def _atribuicoes(
    formatos: tuple[Formato, ...], conteudo: Conteudo, demandas: Sequence[DemandaAtiva]
) -> tuple[AtribuicaoDemanda, ...]:
    atribuicoes = []
    for demanda_id, demanda in sorted(demandas, key=lambda d: d[0]):
        resultado = avaliar_atendimento(demanda, formatos, conteudo)
        if resultado is not Atendimento.NENHUM:
            atribuicoes.append(AtribuicaoDemanda(demanda_id, resultado))
    return tuple(atribuicoes)


def _especificacoes_da_vaga(
    pedidos: Sequence[tuple[DemandaVisual, Atendimento]],
    demandas: Sequence[DemandaAtiva],
    acompanhamento: Acompanhamento,
) -> list[EspecificacaoVisual]:
    pares = set(_PARES_DE_DEMANDA)
    for demanda, nivel in pedidos:
        pares &= _pares_com_nivel(demanda, nivel)
    if not pares:
        return []
    conteudos = {c for _, c in pares}
    # Atributo que nenhuma demanda pediu fica neutro
    escolhidos = [Conteudo.NEUTRO] if Conteudo.NEUTRO in conteudos else sorted(conteudos)
    especificacoes = []
    for conteudo in escolhidos:
        formatos = _ordenar_formatos([f for f, c in pares if c is conteudo])
        especificacoes.append(
            EspecificacaoVisual(
                formatos,
                conteudo,
                acompanhamento,
                PapelVisual.DEMANDA,
                _atribuicoes(formatos, conteudo, demandas),
            )
        )
    return especificacoes


def _resultado(
    especificacoes: Sequence[EspecificacaoVisual], demandas: Sequence[DemandaAtiva]
) -> Resultado:
    resultado = []
    for demanda_id, demanda in sorted(demandas, key=lambda d: d[0]):
        melhor = Atendimento.NENHUM
        for e in especificacoes:
            if e.papel is not PapelVisual.DEMANDA:
                continue
            atual = avaliar_atendimento(demanda, e.formatos, e.conteudo)
            if ordem_atendimento(atual) > ordem_atendimento(melhor):
                melhor = atual
        resultado.append((demanda_id, melhor))
    return tuple(resultado)


@lru_cache(maxsize=4096)
def _alternativas(
    demandas: tuple[DemandaAtiva, ...], vagas: int, acompanhamento: Acompanhamento
) -> tuple[Alternativa, ...]:
    """Alternativas com exatamente essas vagas, cada demanda em no máximo uma delas"""
    opcoes_por_demanda = [
        [None, *((vaga, nivel) for vaga in range(vagas) for nivel in _niveis_possiveis(d))]
        for _, d in demandas
    ]
    encontradas: dict[tuple[EspecificacaoVisual, ...], Alternativa] = {}
    for escolha in product(*opcoes_por_demanda):
        pedidos_por_vaga: list[list[tuple[DemandaVisual, Atendimento]]] = [[] for _ in range(vagas)]
        for (_, demanda), opcao in zip(demandas, escolha, strict=True):
            if opcao is not None:
                pedidos_por_vaga[opcao[0]].append((demanda, opcao[1]))
        if any(not pedidos for pedidos in pedidos_por_vaga):
            continue
        candidatas = [
            _especificacoes_da_vaga(pedidos, demandas, acompanhamento)
            for pedidos in pedidos_por_vaga
        ]
        if any(not c for c in candidatas):
            continue
        for combinacao in product(*candidatas):
            # Comparadas pelo visual, então atribuições diferentes com o mesmo visual se fundem
            especificacoes = _ordenar(combinacao)
            if especificacoes not in encontradas:
                encontradas[especificacoes] = Alternativa(
                    especificacoes, _resultado(especificacoes, demandas)
                )
    return tuple(sorted(encontradas.values(), key=_chave_alternativa))


def _chave_alternativa(alternativa: Alternativa) -> tuple[Any, ...]:
    return tuple(e.chave() for e in alternativa.especificacoes)


def _domina(a: Alternativa, b: Alternativa) -> bool:
    """A domina B se atende toda demanda pelo menos tão bem e alguma melhor, na escala ordinal"""
    pares = [
        (ordem_atendimento(ra), ordem_atendimento(rb))
        for (_, ra), (_, rb) in zip(a.resultado, b.resultado, strict=True)
    ]
    return all(x >= y for x, y in pares) and any(x > y for x, y in pares)


def _nao_dominadas(alternativas: Sequence[Alternativa]) -> list[Alternativa]:
    return [a for a in alternativas if not any(_domina(b, a) for b in alternativas)]


def _todas_integrais(alternativa: Alternativa) -> bool:
    return all(r is Atendimento.INTEGRAL for _, r in alternativa.resultado)


@dataclass(frozen=True)
class MontagemVisuais:
    visuais: tuple[EspecificacaoVisual, ...]
    vagas_em_conflito: int
    conflitos: tuple[Conflito, ...]
    opcoes_equivalentes: tuple[OpcoesEquivalentes, ...]
    # Somente leitura, para o resultado não ser alterado depois de montado
    atendimentos: Mapping[str, AtendimentoDemanda]

    def __post_init__(self) -> None:
        object.__setattr__(self, "visuais", tuple(self.visuais))
        object.__setattr__(self, "conflitos", tuple(self.conflitos))
        object.__setattr__(self, "opcoes_equivalentes", tuple(self.opcoes_equivalentes))
        object.__setattr__(self, "atendimentos", MappingProxyType(dict(self.atendimentos)))


def _motivo_de_vaga(quantidade: QuantidadeVisuais) -> MotivoAtendimento:
    if quantidade.limite_operacional < quantidade.desejada.maximo:
        return MotivoAtendimento.LIMITE_OPERACIONAL
    return MotivoAtendimento.QUANTIDADE_DESEJADA


def _causa_do_conflito(quantidade: QuantidadeVisuais) -> CausaConflito:
    if quantidade.limite_operacional < quantidade.desejada.maximo:
        return CausaConflito.LIMITE_OPERACIONAL
    return CausaConflito.QUANTIDADE_DESEJADA


def _apoio(acompanhamento: Acompanhamento) -> EspecificacaoVisual:
    return EspecificacaoVisual(
        (Formato.ESQUEMA_DE_APOIO,), Conteudo.NEUTRO, acompanhamento, PapelVisual.APOIO, ()
    )


def _vaga_minima(acompanhamento: Acompanhamento) -> EspecificacaoVisual:
    return EspecificacaoVisual(
        FORMATOS_VAGA_MINIMA, Conteudo.NEUTRO, acompanhamento, PapelVisual.DEMANDA, ()
    )


def montar_visuais(
    demandas: Sequence[DemandaAtiva],
    requisitos: Sequence[RequisitoAcompanhamento],
    quantidade: QuantidadeVisuais,
) -> MontagemVisuais:
    """Monta os visuais do plano sem escolher entre alternativas que não se dominam"""
    ids = [demanda_id for demanda_id, _ in demandas]
    if len(ids) != len(set(ids)):
        raise ValueError("As demandas visuais precisam ter ids distintos.")
    # k: menor n que atende tudo integralmente, senão min(máximo, atribuíveis) sem vaga vazia
    acompanhamento = _acompanhamento_global(requisitos)
    maximo = quantidade.permitida.maximo
    atribuiveis = tuple(
        sorted((d for d in demandas if _niveis_possiveis(d[1])), key=lambda d: d[0])
    )

    vagas = 0
    finalistas: list[Alternativa] = []
    if atribuiveis:
        for n in range(1, maximo + 1):
            candidatas = _alternativas(atribuiveis, n, acompanhamento)
            if any(_todas_integrais(a) for a in candidatas):
                vagas, finalistas = n, _nao_dominadas(candidatas)
                break
        else:
            vagas = min(maximo, len(atribuiveis))  # nenhuma quantidade atende tudo
            if vagas:
                finalistas = _nao_dominadas(_alternativas(atribuiveis, vagas, acompanhamento))

    adotados: list[EspecificacaoVisual] = []
    conflitos: list[Conflito] = []
    opcoes: list[OpcoesEquivalentes] = []
    pendentes = 0
    if not atribuiveis:
        # Demanda sem combinação compatível continua sendo demanda e não abre vaga mínima
        if requisitos and not demandas and maximo >= 1:
            adotados.append(_vaga_minima(acompanhamento))
    elif len(finalistas) == 1:
        adotados.extend(finalistas[0].especificacoes)
    elif finalistas:
        consenso = _consenso([a.especificacoes for a in finalistas])
        adotados.extend(consenso.elements())
        residuos = [
            Alternativa(
                _ordenar(list((Counter(a.especificacoes) - consenso).elements())), a.resultado
            )
            for a in finalistas
        ]
        pendentes = vagas - sum(consenso.values())
        if len({r.resultado for r in residuos}) == 1:
            opcoes.append(
                OpcoesEquivalentes(
                    pendentes, residuos[0].resultado, tuple(r.especificacoes for r in residuos)
                )
            )
        else:
            variaveis = tuple(
                demanda_id
                for demanda_id, _ in residuos[0].resultado
                if len({r.resultado_de(demanda_id) for r in residuos}) > 1
            )
            conflitos.append(
                Conflito(_causa_do_conflito(quantidade), pendentes, variaveis, tuple(residuos))
            )

    adotados_ordenados = _ordenar(adotados)
    total = len(adotados_ordenados) + pendentes
    apoios = [_apoio(acompanhamento)] * max(0, quantidade.permitida.minimo - total)

    atendimentos = _atender_demandas(
        demandas, atribuiveis, adotados_ordenados, finalistas, pendentes > 0, vagas, quantidade
    )
    atendimentos.update(
        _atender_requisitos(
            requisitos, adotados_ordenados, pendentes > 0, _motivo_sem_visual(quantidade)
        )
    )
    return MontagemVisuais(
        visuais=(*adotados_ordenados, *apoios),
        vagas_em_conflito=sum(c.vagas for c in conflitos),
        conflitos=tuple(conflitos),
        opcoes_equivalentes=tuple(opcoes),
        atendimentos=atendimentos,
    )


def _atender_demandas(
    demandas: Sequence[DemandaAtiva],
    atribuiveis: Sequence[DemandaAtiva],
    adotados: Sequence[EspecificacaoVisual],
    finalistas: Sequence[Alternativa],
    ha_pendencia: bool,
    vagas: int,
    quantidade: QuantidadeVisuais,
) -> dict[str, AtendimentoDemanda]:
    ids_atribuiveis = {demanda_id for demanda_id, _ in atribuiveis}
    base = dict(_resultado(adotados, demandas))
    atendimentos: dict[str, AtendimentoDemanda] = {}
    for demanda_id, demanda in demandas:
        if demanda_id not in ids_atribuiveis:
            atendimentos[demanda_id] = AtendimentoDemanda(
                demanda_id,
                SituacaoAtendimento.DEFINIDO,
                Atendimento.NENHUM,
                motivo=MotivoAtendimento.SEM_COMBINACAO_COMPATIVEL,
            )
            continue
        if vagas == 0:
            atendimentos[demanda_id] = AtendimentoDemanda(
                demanda_id,
                SituacaoAtendimento.DEFINIDO,
                Atendimento.NENHUM,
                motivo=_motivo_de_vaga(quantidade),
            )
            continue
        valores = {a.resultado_de(demanda_id) for a in finalistas} if ha_pendencia else set()
        if len(valores) > 1:
            ordenados = sorted(valores, key=ordem_atendimento)
            atendimentos[demanda_id] = AtendimentoDemanda(
                demanda_id,
                SituacaoAtendimento.DEPENDE_DO_CONFLITO,
                melhor=ordenados[-1],
                pior=ordenados[0],
                motivo=MotivoAtendimento.CONFLITO_NAO_RESOLVIDO,
            )
            continue
        resultado = valores.pop() if valores else base[demanda_id]
        situacao = (
            SituacaoAtendimento.DEFINIDO
            if base[demanda_id] is resultado
            else SituacaoAtendimento.GARANTIDO_PELAS_ALTERNATIVAS
        )
        motivo = None
        if resultado is not Atendimento.INTEGRAL:
            # Defesa: com vaga, quem pode ser integral só fica abaixo disso dentro de conflito
            if Atendimento.INTEGRAL not in _niveis_possiveis(demanda):
                motivo = MotivoAtendimento.SEM_COMBINACAO_COMPATIVEL
            elif resultado is Atendimento.PARCIAL:
                motivo = MotivoAtendimento.COMPOSICAO_PARCIAL
            else:
                motivo = _motivo_de_vaga(quantidade)
        atendimentos[demanda_id] = AtendimentoDemanda(
            demanda_id, situacao, resultado, motivo=motivo
        )
    return atendimentos


def _motivo_sem_visual(quantidade: QuantidadeVisuais) -> MotivoAtendimento:
    # Com vaga sobrando, faltar visual de demanda só acontece quando nenhuma demanda tem combinação
    if quantidade.permitida.maximo == 0:
        return _motivo_de_vaga(quantidade)
    return MotivoAtendimento.SEM_COMBINACAO_COMPATIVEL


def _atender_requisitos(
    requisitos: Sequence[RequisitoAcompanhamento],
    adotados: Sequence[EspecificacaoVisual],
    ha_pendencia: bool,
    motivo_sem_visual: MotivoAtendimento,
) -> dict[str, AtendimentoDemanda]:
    # Condição exigida pelo plano: a aplicação de fato é confirmada só na geração
    tem_visual_de_demanda = any(e.papel is PapelVisual.DEMANDA for e in adotados)
    atendimentos = {}
    for requisito in requisitos:
        if tem_visual_de_demanda:
            atendimento = AtendimentoDemanda(
                requisito.demanda_id, SituacaoAtendimento.DEFINIDO, Atendimento.INTEGRAL
            )
        elif ha_pendencia:
            atendimento = AtendimentoDemanda(
                requisito.demanda_id,
                SituacaoAtendimento.GARANTIDO_PELAS_ALTERNATIVAS,
                Atendimento.INTEGRAL,
            )
        else:
            atendimento = AtendimentoDemanda(
                requisito.demanda_id,
                SituacaoAtendimento.DEFINIDO,
                Atendimento.NENHUM,
                motivo=motivo_sem_visual,
            )
        atendimentos[requisito.demanda_id] = atendimento
    return atendimentos


def plano_legado(catalogo: Catalogo = CATALOGO) -> PlanoDePersonalizacao:
    return PlanoDePersonalizacao(
        versao_regras=catalogo.versao,
        status_catalogo=catalogo.status,
        modo=ModoPlano.LEGADO,
        regras=None,
        quantidade=None,
        requisitos_acompanhamento=None,
        visuais=None,
        vagas_em_conflito=None,
        conflitos=None,
        opcoes_equivalentes=None,
        atendimentos=None,
    )


def montar_plano(
    perfil: Perfil, limite_operacional: int, catalogo: Catalogo = CATALOGO
) -> PlanoDePersonalizacao:
    """Plano do perfil; sem pontuação o catálogo não se aplica e vale o comportamento legado"""
    _validar_limite(limite_operacional)
    pontuacao = perfil.pontuacao
    if pontuacao is None:
        return plano_legado(catalogo)

    preferencias = (
        PreferenciaDimensao(perfil.estilo_processamento, pontuacao.estilo_processamento),
        PreferenciaDimensao(perfil.percepcao, pontuacao.percepcao),
        PreferenciaDimensao(perfil.entrada, pontuacao.entrada),
        PreferenciaDimensao(perfil.compreensao, pontuacao.compreensao),
    )
    regras = selecionar_regras(preferencias, catalogo)
    regra_entrada = next((r for r in regras if r.dimensao is Dimensao.ENTRADA), None)
    quantidade = calcular_quantidade(
        faixa_desejada(regra_entrada, catalogo), limite_operacional, regra_entrada
    )
    demandas = tuple((r.id, r.demanda_visual) for r in regras if r.demanda_visual is not None)
    requisitos = tuple(
        RequisitoAcompanhamento(
            r.id, r.demanda_acompanhamento.acompanhamento, r.demanda_acompanhamento.abrangencia
        )
        for r in regras
        if r.demanda_acompanhamento is not None
    )
    montagem = montar_visuais(demandas, requisitos, quantidade)
    # Atendimentos na ordem das dimensões, a mesma das regras
    atendimentos = tuple(
        montagem.atendimentos[r.id] for r in regras if r.id in montagem.atendimentos
    )
    return PlanoDePersonalizacao(
        versao_regras=catalogo.versao,
        status_catalogo=catalogo.status,
        modo=ModoPlano.PONTUACAO,
        regras=regras,
        quantidade=quantidade,
        requisitos_acompanhamento=requisitos,
        visuais=montagem.visuais,
        vagas_em_conflito=montagem.vagas_em_conflito,
        conflitos=montagem.conflitos,
        opcoes_equivalentes=montagem.opcoes_equivalentes,
        atendimentos=atendimentos,
    )
