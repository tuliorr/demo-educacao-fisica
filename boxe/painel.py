"""Prévia e métricas redimensionáveis para o painel ao vivo."""

import tkinter as tk
from dataclasses import dataclass

import cv2
import numpy as np

from . import cinematica, desafio
from .analisar import CORES


FUNDO = "#101720"
CARTAO = "#192533"
TEXTO = "#f2f6fc"
SUAVE = "#b8c7d7"
AZUL = "#8bdfff"
VERDE = "#a5e9bf"


@dataclass(frozen=True)
class QuadroAoVivo:
    imagem: np.ndarray
    historico: tuple
    marcas: tuple
    jabs: int
    diretos: int
    ultimo_golpe: tuple[str, float | None, float | None] | None
    pose_visivel: bool
    tempo_rodada: float | None
    mais_veloz: tuple[str, float] | None


class AreaImagem(tk.Canvas):
    def __init__(self, pai, fundo):
        super().__init__(pai, width=1, height=1, bg=fundo, highlightthickness=0)
        self.foto = None
        self.figura = self.create_image(0, 0)
        self.aviso = self.create_text(0, 0, fill=SUAVE, font=("TkDefaultFont", 12))
        self.bind("<Configure>", self.centralizar)

    def centralizar(self, evento):
        centro = evento.width // 2, evento.height // 2
        self.coords(self.figura, *centro)
        self.coords(self.aviso, *centro)

    def mostrar(self, imagem):
        rgb = cv2.cvtColor(imagem, cv2.COLOR_BGR2RGB)
        altura, largura = rgb.shape[:2]
        dados = f"P6\n{largura} {altura}\n255\n".encode("ascii") + rgb.tobytes()
        self.foto = tk.PhotoImage(data=dados, format="PPM", master=self)
        self.itemconfigure(self.figura, image=self.foto)
        self.itemconfigure(self.aviso, text="")

    def limpar(self, texto):
        self.itemconfigure(self.figura, image="")
        self.foto = None
        self.itemconfigure(self.aviso, text=texto)


def formatar_medida(valor, unidade):
    return "—" if valor is None else f"{valor:.1f} {unidade}".replace(".", ",")


class Visualizacao(tk.Frame):
    def __init__(self, pai):
        super().__init__(pai, bg=FUNDO)
        self.columnconfigure(0, weight=3, uniform="projecao")
        self.columnconfigure(1, weight=2, uniform="projecao")
        self.rowconfigure(0, weight=1)

        esquerda = tk.Frame(self, bg=FUNDO)
        esquerda.grid(row=0, column=0, sticky="nsew", padx=(0, 12))
        esquerda.columnconfigure(0, weight=1)
        esquerda.rowconfigure(1, weight=1)

        cabecalho = tk.Frame(esquerda, bg=CARTAO, padx=12, pady=8)
        cabecalho.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        cabecalho.columnconfigure(0, weight=1)
        self.fase = tk.Label(cabecalho, bg=CARTAO, fg=TEXTO, font=("TkDefaultFont", 14, "bold"))
        self.fase.grid(row=0, column=0, sticky="w")
        self.detalhe = tk.Label(cabecalho, bg=CARTAO, fg=SUAVE, font=("TkDefaultFont", 11))
        self.detalhe.grid(row=1, column=0, sticky="w")
        self.cronometro = tk.Label(cabecalho, bg=CARTAO, fg=AZUL, font=("TkDefaultFont", 27, "bold"))
        self.cronometro.grid(row=0, column=1, rowspan=2, sticky="e", padx=(8, 0))

        self.video = AreaImagem(esquerda, "#090e14")
        self.video.grid(row=1, column=0, sticky="nsew")

        direita = tk.Frame(self, bg=FUNDO)
        direita.grid(row=0, column=1, sticky="nsew")
        direita.columnconfigure(0, weight=1)
        direita.rowconfigure((2, 3), weight=1, uniform="graficos")
        contadores = tk.Frame(direita, bg=FUNDO)
        contadores.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        self.contadores = []
        for coluna, titulo in enumerate(("Jabs", "Diretos", "Total")):
            contadores.columnconfigure(coluna, weight=1, uniform="contadores")
            cartao = tk.Frame(contadores, bg=CARTAO, pady=4)
            cartao.grid(row=0, column=coluna, sticky="ew", padx=(0, 6 if coluna < 2 else 0))
            valor = tk.Label(cartao, bg=CARTAO, fg=TEXTO, font=("TkDefaultFont", 21, "bold"))
            valor.pack()
            tk.Label(cartao, text=titulo, bg=CARTAO, fg=SUAVE, font=("TkDefaultFont", 11)).pack()
            self.contadores.append(valor)

        picos = tk.Frame(direita, bg=CARTAO, padx=10, pady=5)
        picos.grid(row=1, column=0, sticky="ew", pady=(0, 8))
        self.golpe = tk.Label(picos, bg=CARTAO, fg=TEXTO, font=("TkDefaultFont", 12, "bold"))
        self.golpe.pack(anchor="w")
        self.picos = tk.Label(picos, bg=CARTAO, fg=SUAVE, font=("TkDefaultFont", 11))
        self.picos.pack(anchor="w")

        self.graficos = []
        for linha, titulo in enumerate(("Velocidade do punho (T/s)", "Aceleração do punho (T/s²)"), start=2):
            cartao = tk.Frame(direita, bg=CARTAO, padx=6, pady=4)
            cartao.grid(row=linha, column=0, sticky="nsew", pady=(0, 6))
            tk.Label(cartao, text=titulo, bg=CARTAO, fg=TEXTO, font=("TkDefaultFont", 12, "bold")).pack(anchor="w")
            grafico = AreaImagem(cartao, "#141920")
            grafico.pack(fill="both", expand=True)
            self.graficos.append(grafico)

        legenda = tk.Frame(direita, bg=FUNDO)
        legenda.grid(row=4, column=0, sticky="ew")
        for lado, rotulo in (("esquerda", "Punho esquerdo"), ("direita", "Punho direito")):
            b, g, r = CORES[lado]
            tk.Label(legenda, text=rotulo, bg=FUNDO, fg=f"#{r:02x}{g:02x}{b:02x}",
                     font=("TkDefaultFont", 10, "bold")).pack(side="left", padx=(0, 8))
        tk.Label(legenda, text="Últimos 4 s", bg=FUNDO, fg=SUAVE, font=("TkDefaultFont", 10)).pack(side="right")
        self.limpar()

    def limpar(self, mensagem="Ative a câmera para começar"):
        self.fase.configure(text="Prévia da câmera")
        self.detalhe.configure(text="")
        self.cronometro.configure(text="")
        self.video.limpar(mensagem)
        for grafico in self.graficos:
            grafico.limpar("Aguardando a câmera")
        self.atualizar_golpes(0, 0, None)

    def atualizar_golpes(self, jabs, diretos, ultimo):
        for rotulo, total in zip(self.contadores, (jabs, diretos, jabs + diretos)):
            rotulo.configure(text=total)
        tipo, velocidade, aceleracao = ("—", None, None) if ultimo is None else ultimo
        self.golpe.configure(text=f"Último golpe · {tipo.capitalize()}")
        self.picos.configure(text=f"Pico vel. {formatar_medida(velocidade, 'T/s')}   "
                                  f"Pico acel. {formatar_medida(aceleracao, 'T/s²')}")

    def atualizar(self, quadro):
        tempo = quadro.tempo_rodada
        cor = AZUL
        relogio = ""
        if tempo is None:
            fase = "Câmera ao vivo"
            detalhe = "Pose detectada" if quadro.pose_visivel else "Pose não detectada"
        elif tempo < desafio.PREPARACAO_S:
            fase = "Prepare-se"
            detalhe = "Aguarde a largada"
        else:
            em_andamento = desafio.em_andamento(tempo)
            fase = "Rodada em andamento" if em_andamento else "Resultado da rodada"
            cor = VERDE if em_andamento else AZUL
            detalhe = "Sem velocidade estimada"
            if quadro.mais_veloz is not None:
                tipo, pico = quadro.mais_veloz
                detalhe = f"Mais veloz · {pico:.2f} T/s ({tipo})".replace(".", ",")
        if tempo is not None:
            relogio = f"00:{desafio.segundos_restantes(tempo):02}"
        self.fase.configure(text=fase)
        self.detalhe.configure(text=detalhe)
        self.cronometro.configure(text=relogio, fg=cor)
        self.atualizar_golpes(quadro.jabs, quadro.diretos, quadro.ultimo_golpe)

        altura, largura = quadro.imagem.shape[:2]
        escala = min(self.video.winfo_width() / largura, self.video.winfo_height() / altura)
        if escala > 0:
            tamanho = max(1, round(largura * escala)), max(1, round(altura * escala))
            interpolacao = cv2.INTER_AREA if escala < 1 else cv2.INTER_LINEAR
            self.video.mostrar(cv2.resize(quadro.imagem, tamanho, interpolation=interpolacao))
        for indice, area in enumerate(self.graficos):
            grafico = cinematica.grafico_ao_vivo(area.winfo_width(), area.winfo_height(), quadro.historico,
                                                quadro.marcas, CORES, indice)
            area.mostrar(grafico)
