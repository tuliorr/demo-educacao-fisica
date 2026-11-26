"""Rodada cronometrada, classificações e painel do desafio de boxe."""

import wave
from dataclasses import dataclass
from math import ceil, isfinite
from unicodedata import normalize

import cv2
import numpy as np


PREPARACAO_S = 3
DURACAO_S = 20
FIM_S = PREPARACAO_S + DURACAO_S
ALTURA_PAINEL = 132
FUNDO = (35, 27, 21)
BRANCO = (244, 247, 250)
SUAVE = (196, 178, 157)
DESTAQUE = (255, 219, 108)
ATIVO = (134, 226, 114)


def em_andamento(tempo):
    return tempo is not None and PREPARACAO_S <= tempo < FIM_S


def segundos_restantes(tempo):
    if tempo is None:
        return DURACAO_S
    if tempo < PREPARACAO_S:
        return ceil(PREPARACAO_S - tempo)
    return max(0, ceil(FIM_S - tempo))


class Rodada:
    def __init__(self):
        self.total_golpes = 0
        self.pico_vel = None
        self.tipo_mais_veloz = None

    @property
    def resumo(self):
        veloz = "Sem medida" if self.pico_vel is None else f"{self.pico_vel:.2f} T/s ({self.tipo_mais_veloz})"
        return f"Golpes: {self.total_golpes}    |    Mais veloz: {veloz}"

    def registrar(self, tempo, eventos):
        if em_andamento(tempo):
            for golpe in eventos:
                self.total_golpes += 1
                if golpe.pico_vel is None or not isfinite(golpe.pico_vel):
                    continue
                pico = round(golpe.pico_vel, 2)
                if self.pico_vel is None or pico > self.pico_vel:
                    self.pico_vel = pico
                    self.tipo_mais_veloz = golpe.tipo

    def atualizar(self, frame, tempo, eventos):
        self.registrar(tempo, eventos)
        return sobrepor_painel(frame, self, tempo)


@dataclass(frozen=True)
class ResultadoAluno:
    nome: str
    total_golpes: int
    pico_vel: float | None
    tipo_mais_veloz: str | None


def normalizar_nome(nome):
    return normalize("NFC", " ".join(nome.split()))


class Ranking:
    def __init__(self):
        self.melhores_totais = {}
        self.mais_velozes = {}

    def registrar(self, nome, rodada):
        nome = normalizar_nome(nome)
        if not nome:
            raise ValueError("Digite o nome do aluno.")
        chave = nome.casefold()
        resultado = ResultadoAluno(nome, rodada.total_golpes, rodada.pico_vel, rodada.tipo_mais_veloz)
        anterior = self.melhores_totais.get(chave)
        if anterior is None or resultado.total_golpes > anterior.total_golpes:
            self.melhores_totais[chave] = resultado
        anterior = self.mais_velozes.get(chave)
        if resultado.pico_vel is not None and (anterior is None or resultado.pico_vel > anterior.pico_vel):
            self.mais_velozes[chave] = resultado

    def remover(self, nome):
        chave = normalizar_nome(nome).casefold()
        self.melhores_totais.pop(chave, None)
        self.mais_velozes.pop(chave, None)

    def classificar(self, *, por_velocidade=False):
        melhores = self.mais_velozes if por_velocidade else self.melhores_totais

        def pontuacao(aluno):
            return aluno.pico_vel if por_velocidade else aluno.total_golpes

        resultados = sorted(melhores.values(), key=lambda aluno: (-pontuacao(aluno), aluno.nome.casefold()))
        anterior = None
        for indice, aluno in enumerate(resultados, start=1):
            valor = pontuacao(aluno)
            if valor != anterior:
                posicao, anterior = indice, valor
            yield posicao, aluno


def gerar_sinais(duracao=PREPARACAO_S + 0.15):
    taxa = 44100
    tempo = np.arange(round(taxa * 0.085)) / taxa
    amostras = np.zeros(ceil(duracao * taxa), dtype="<i2")
    envelope = np.sin(np.pi * tempo / (len(tempo) / taxa)) ** 2
    for segundo in range(PREPARACAO_S + 1):
        freq = 1040 if segundo == PREPARACAO_S else 620
        pulso = (14000 * envelope * np.sin(2 * np.pi * freq * tempo)).astype("<i2")
        inicio = segundo * taxa
        amostras[inicio:inicio + len(pulso)] = pulso
    return amostras, taxa


def gravar_sinais(caminho, duracao):
    amostras, taxa = gerar_sinais(duracao)
    with wave.open(str(caminho), "wb") as audio:
        audio.setparams((1, 2, taxa, 0, "NONE", "not compressed"))
        audio.writeframes(amostras.tobytes())


def texto(frame, rotulo, posicao, tamanho, cor=BRANCO, espessura=1):
    cv2.putText(frame, rotulo, posicao, cv2.FONT_HERSHEY_SIMPLEX, tamanho, cor, espessura, cv2.LINE_AA)


def sobrepor_painel(frame, rodada, tempo):
    largura = frame.shape[1]
    painel = np.full((ALTURA_PAINEL, largura, 3), FUNDO, dtype=np.uint8)
    texto(painel, f"DESAFIO DE {DURACAO_S} S", (16, 24), 0.59, DESTAQUE, 2)
    cor = DESTAQUE
    restante = segundos_restantes(tempo)
    progresso = 0.0
    if tempo is None:
        titulo = "Pronto para comecar"
        detalhe = f"Fique em guarda e clique em Desafio de {DURACAO_S} s"
    elif tempo < PREPARACAO_S:
        titulo = "Prepare-se"
        detalhe = f"Comece quando o cronometro mostrar 00:{DURACAO_S:02}"
    elif em_andamento(tempo):
        titulo = "Rodada em andamento"
        detalhe = rodada.resumo
        progresso = (tempo - PREPARACAO_S) / DURACAO_S
        cor = ATIVO
    else:
        titulo = "Resultado da rodada"
        detalhe = rodada.resumo
        progresso = 1.0

    texto(painel, titulo, (16, 60), 0.88, BRANCO, 2)
    texto(painel, detalhe, (17, 92), 0.56, SUAVE)
    cv2.rectangle(painel, (largura - 149, 33), (largura - 16, 94), (57, 45, 36), -1)
    texto(painel, f"00:{restante:02}", (largura - 132, 75), 1.13, cor, 2)
    cv2.rectangle(painel, (16, 111), (largura - 16, 116), (78, 64, 51), -1)
    if progresso > 0:
        cv2.rectangle(painel, (16, 111), (16 + round(progresso * (largura - 32)), 116), cor, -1)

    return np.concatenate((painel, frame), axis=0)
