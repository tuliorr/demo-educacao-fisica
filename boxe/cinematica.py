"""Deriva e desenha o movimento dos punhos a partir de posições 3D relativas."""

from math import ceil, exp
from typing import NamedTuple

import cv2
import numpy as np


LARGURA_MINIMA = 640
ALTURA_PAINEL = 240
JANELA_S = 4.0
INTERVALO_MAXIMO_S = 0.25
SUAVIZACAO_S = 0.045
FUNDO = (32, 25, 20)
TEXTO = (231, 235, 240)
TEXTO_EIXO = (171, 160, 151)
GRADE = (72, 58, 49)
MARCA_GOLPE = (115, 101, 91)


class Medida(NamedTuple):
    velocidade: float | None = None
    aceleracao: float | None = None


class CinematicaPunho:
    def __init__(self):
        self.anterior = None
        self.velocidade = None

    def atualizar(self, tempo, posicao):
        if posicao is None or not np.isfinite(posicao).all():
            return Medida()

        anterior = self.anterior
        self.anterior = tempo, posicao
        if anterior is None or not 0 < tempo - anterior[0] <= INTERVALO_MAXIMO_S:
            self.velocidade = None
            return Medida()

        dt = tempo - anterior[0]
        velocidade = (posicao - anterior[1]) / dt
        aceleracao = None
        if self.velocidade is not None:
            peso = 1 - exp(-dt / SUAVIZACAO_S)
            velocidade = self.velocidade + peso * (velocidade - self.velocidade)
            aceleracao = float(np.linalg.norm(velocidade - self.velocidade) / dt)
        self.velocidade = velocidade
        return Medida(float(np.linalg.norm(velocidade)), aceleracao)


def texto(imagem, valor, x, y, tamanho=0.46, cor=TEXTO):
    cv2.putText(imagem, valor, (x, y), cv2.FONT_HERSHEY_SIMPLEX, tamanho, cor, 1, cv2.LINE_AA)


def desenhar_eixo(painel, inicio, historico, golpes, cores, topo, indice, titulo, passo, *, altura=48, escala=1):
    esquerda, direita = round(46 * escala), painel.shape[1] - round(24 * escala)
    inferior = topo + altura
    valores = [medida[indice] for _, medidas in historico for medida in medidas.values()
               if medida[indice] is not None]
    limite = max(passo, ceil(max(valores, default=0) / passo) * passo)

    def x(tempo):
        return round(esquerda + (tempo - inicio) / JANELA_S * (direita - esquerda))

    if titulo:
        texto(painel, titulo, esquerda, topo - 7)
    for y, valor in ((topo, limite), (inferior, 0)):
        cv2.line(painel, (esquerda, y), (direita, y), GRADE, 1)
        texto(painel, str(valor), 8, y + 4, 0.4 * escala, TEXTO_EIXO)
    for segundo in range(int(JANELA_S) + 1):
        coluna = x(inicio + segundo)
        cv2.line(painel, (coluna, topo), (coluna, inferior), GRADE, 1)
        if indice == 1:
            texto(painel, f"{inicio + segundo:.1f}", coluna - round(9 * escala), inferior + round(16 * escala),
                  0.38 * escala, TEXTO_EIXO)

    for tempo, tipo, lado in golpes:
        coluna = x(tempo)
        cv2.line(painel, (coluna, topo), (coluna, inferior), MARCA_GOLPE, 1)
        if indice == 0:
            texto(painel, tipo[0].upper(), coluna + 2, topo + round(11 * escala), 0.36 * escala, cores[lado])

    if not valores:
        texto(painel, "Sem medidas", esquerda + 8, topo + min(31, altura - 2), 0.45 * escala, TEXTO_EIXO)
        return
    for lado, cor in cores.items():
        anterior = None
        lacuna = False
        for tempo, medidas in historico:
            valor = medidas[lado][indice]
            if valor is None:
                lacuna = True
                continue
            ponto = (x(tempo), round(inferior - valor / limite * (inferior - topo)))
            if anterior is None or tempo - anterior[0] > INTERVALO_MAXIMO_S:
                cv2.circle(painel, ponto, round(escala), cor, -1, cv2.LINE_AA)
            else:
                cv2.line(painel, anterior[1], ponto, cor, 1 if lacuna else round(2 * escala), cv2.LINE_AA)
            anterior = tempo, ponto
            lacuna = False


def grafico_ao_vivo(largura, altura, historico, golpes, cores, indice):
    painel = np.full((altura, largura, 3), FUNDO, dtype=np.uint8)
    if largura < 150 or altura < 45:
        return painel
    inicio = max(0, historico[-1][0] - JANELA_S) if historico else 0
    desenhar_eixo(painel, inicio, historico, golpes, cores, 12, indice, "", (5, 50)[indice],
                  altura=altura - 36, escala=1.4)
    return painel


def compor_painel(frame, historico, golpes, ultimo_golpe, cores):
    largura = max(frame.shape[1], LARGURA_MINIMA)
    painel = np.full((ALTURA_PAINEL, largura, 3), FUNDO, dtype=np.uint8)
    texto(painel, "Movimento dos punhos | T = comprimento do tronco", 12, 21)
    texto(painel, "Esquerdo", largura - 162, 21, cor=cores["esquerda"])
    texto(painel, "Direito", largura - 81, 21, cor=cores["direita"])

    resumo = "J = jab   D = direto"
    if ultimo_golpe is not None:
        tipo, pico_v, pico_a = ultimo_golpe
        vel = "--" if pico_v is None else f"{pico_v:.1f} T/s"
        acel = "--" if pico_a is None else f"{pico_a:.1f} T/s^2"
        resumo += f"   |   Ultimo: {tipo}   Pico vel. {vel}   Pico acel. {acel}"
    texto(painel, resumo, 12, 43, cor=TEXTO_EIXO)

    inicio = max(0.0, historico[-1][0] - JANELA_S)
    desenhar_eixo(painel, inicio, historico, golpes, cores, 72, 0, "Velocidade (T/s)", 5)
    desenhar_eixo(painel, inicio, historico, golpes, cores, 151, 1, "Aceleracao (T/s^2)", 50)
    texto(painel, "Tempo (s)", largura // 2 - 30, 231, 0.4, TEXTO_EIXO)

    margem = largura - frame.shape[1]
    video = cv2.copyMakeBorder(frame, 0, 0, margem // 2, margem - margem // 2, cv2.BORDER_CONSTANT)
    return np.concatenate((video, painel), axis=0)
