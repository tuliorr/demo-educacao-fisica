"""Painel de boxe para analisar um vídeo ou usar uma câmera ao vivo."""

import os
import shutil
import subprocess
import sys
import tkinter as tk
from collections import deque
from contextlib import ExitStack
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from queue import Empty, SimpleQueue
from threading import Event, Thread
from time import perf_counter
from tkinter import filedialog, messagebox, ttk
from uuid import uuid4

import cv2
import sounddevice

from boxe import analisar as boxe
from boxe import desafio


MODELO_BOXE = boxe.PASTA / "modelos" / "pose_landmarker_full.task"


@dataclass(frozen=True)
class Retorno:
    mensagem: str
    pasta: Path | None = None
    limpar: bool = True
    rodada: desafio.Rodada | None = None


def listar_cameras():
    if sys.platform == "darwin":
        from AVFoundation import AVCaptureDevice, AVMediaTypeMuxed, AVMediaTypeVideo

        # O backend do OpenCV concatena vídeo e muxed e ordena os índices por uniqueID.
        dispositivos = list(AVCaptureDevice.devicesWithMediaType_(AVMediaTypeVideo))
        dispositivos.extend(AVCaptureDevice.devicesWithMediaType_(AVMediaTypeMuxed))
        dispositivos.sort(key=lambda dispositivo: dispositivo.uniqueID())
        return {f"{dispositivo.localizedName()} · {indice}": (indice, cv2.CAP_AVFOUNDATION)
                for indice, dispositivo in enumerate(dispositivos)}

    from cv2_enumerate_cameras import enumerate_cameras

    cameras = {}
    backends = ((cv2.CAP_DSHOW, "DirectShow"), (cv2.CAP_MSMF, "Media Foundation"))
    for backend, nome_backend in backends:
        for dispositivo in enumerate_cameras(backend):
            rotulo = f"{dispositivo.name} · {dispositivo.index} ({nome_backend})"
            cameras[rotulo] = dispositivo.index, dispositivo.backend
    return cameras


def rodar_camera(dispositivo, guarda, parar, mostrar, iniciar_rodada, concluir_rodada):
    indice, backend = dispositivo
    cap = cv2.VideoCapture(indice, backend)
    try:
        if not cap.isOpened():
            raise ValueError("A câmera selecionada não abriu. Confira a conexão e a permissão de câmera.")
        if backend != cv2.CAP_AVFOUNDATION:
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
        with ExitStack() as recursos:
            sessao = boxe.SessaoBoxe(MODELO_BOXE, guarda)
            recursos.callback(sessao.close)

            rodada = None
            inicio_rodada = None
            som_iniciado = False
            amostras, taxa = desafio.gerar_sinais()

            quadro = 0
            inicio = perf_counter()
            while not parar.is_set():
                if inicio_rodada is None and iniciar_rodada.is_set():
                    iniciar_rodada.clear()
                    sessao.reiniciar()
                    rodada = desafio.Rodada()
                    try:
                        sounddevice.play(amostras, taxa, blocking=False, latency="low")
                    except sounddevice.PortAudioError:
                        # A contagem visual também permite iniciar sem saída de áudio.
                        pass
                    else:
                        if not som_iniciado:
                            recursos.callback(sounddevice.stop)
                            som_iniciado = True
                    inicio_rodada = perf_counter()

                ok, frame = cap.read()
                if not ok:
                    raise ValueError("A câmera parou de enviar imagens. Reconecte o dispositivo e tente novamente.")
                captura = perf_counter()
                altura, largura = frame.shape[:2]
                if max(altura, largura) > 960:
                    escala = 960 / max(altura, largura)
                    frame = cv2.resize(frame, None, fx=escala, fy=escala, interpolation=cv2.INTER_AREA)
                tempo_rodada = desafio.FIM_S if inicio_rodada is None else captura - inicio_rodada
                contar_golpes = rodada is None or desafio.em_andamento(tempo_rodada)
                frame = sessao.processar(frame, captura - inicio, quadro, contar_golpes=contar_golpes)
                if rodada is not None:
                    frame = rodada.atualizar(frame, tempo_rodada, sessao.eventos_quadro)
                mostrar(frame)
                if inicio_rodada is not None and tempo_rodada >= desafio.FIM_S:
                    inicio_rodada = None
                    concluir_rodada(rodada)
                quadro += 1
    finally:
        cap.release()


def rodar_video(video, guarda, mostrar):
    base = boxe.PASTA / "resultados"
    base.mkdir(exist_ok=True)
    destino = base / f"demo-{datetime.now():%Y%m%d-%H%M%S}-{uuid4().hex[:6]}"
    destino.mkdir()
    try:
        boxe.analisar(video, destino, MODELO_BOXE, guarda, mostrar=mostrar)
    except Exception:
        shutil.rmtree(destino)
        raise
    return destino


class Painel:
    def __init__(self, janela):
        self.janela = janela
        self.quadros = deque(maxlen=1)
        self.mensagens = SimpleQueue()
        self.parar = Event()
        self.sinal_rodada = Event()
        self.ativo = False
        self.camera_pronta = False
        self.fechando = False
        self.resultado = None
        self.foto = None
        self.nome_rodada = None
        self.ranking = desafio.Ranking()
        self.janela_ranking = None
        self.cameras = {}

        janela.title("RAIA | Seminário de Educação Física")
        janela.geometry("960x720")
        janela.minsize(700, 460)
        janela.columnconfigure(0, weight=1)
        janela.rowconfigure(2, weight=1)
        janela.protocol("WM_DELETE_WINDOW", self.fechar)

        cabecalho = ttk.Frame(janela, padding=(16, 14, 16, 8))
        cabecalho.grid(row=0, sticky="ew")
        ttk.Label(cabecalho, text="Boxe de sombra", font=("TkDefaultFont", 17, "bold")).pack(anchor="w")
        ttk.Label(cabecalho, text="Enquadre uma pessoa, com os dois braços visíveis.").pack(anchor="w", pady=(4, 0))

        barra = ttk.Frame(janela, padding=(16, 4, 16, 10))
        barra.grid(row=1, sticky="ew")
        controles = ttk.Frame(barra)
        controles.pack(fill="x")
        ttk.Label(controles, text="Mão dianteira").pack(side="left")
        self.guarda = ttk.Combobox(controles, values=tuple(boxe.BRACOS), state="readonly", width=8)
        self.guarda.set("esquerda")
        self.guarda.pack(side="left", padx=(4, 12))
        ttk.Label(controles, text="Câmera").pack(side="left")
        self.camera = ttk.Combobox(controles, state="readonly", width=24)
        self.camera.pack(side="left", padx=(4, 6))
        self.atualizar_cameras = ttk.Button(controles, text="Atualizar", command=self.carregar_cameras)
        self.atualizar_cameras.pack(side="left", padx=(0, 12))
        self.abrir_camera = ttk.Button(controles, text="Ativar câmera", command=self.iniciar_camera)
        self.abrir_camera.pack(side="left", padx=(0, 6))
        self.interromper = ttk.Button(controles, text="Parar", command=self.parar.set, state="disabled")
        self.interromper.pack(side="left")

        botoes_desafio = ttk.Frame(barra)
        botoes_desafio.pack(fill="x", pady=(6, 0))
        self.abrir_video = ttk.Button(botoes_desafio, text="Escolher vídeo…", command=self.escolher_video)
        self.abrir_video.pack(side="left", padx=(0, 12))
        ttk.Label(botoes_desafio, text="Aluno").pack(side="left")
        self.nome_aluno = ttk.Entry(botoes_desafio, width=25)
        self.nome_aluno.pack(side="left", padx=(4, 6))
        self.comecar_rodada = ttk.Button(botoes_desafio, text=f"Desafio de {desafio.DURACAO_S} s",
                                       command=self.iniciar_rodada, state="disabled")
        self.comecar_rodada.pack(side="left", padx=(0, 6))
        self.abrir_ranking = ttk.Button(botoes_desafio, text="Ranking", command=self.mostrar_ranking)
        self.abrir_ranking.pack(side="left")

        self.tela = tk.Label(janela, bg="#17212b", fg="#e0e8ef", text="Escolha uma fonte para começar",
                             font=("TkDefaultFont", 13), borderwidth=0)
        self.tela.grid(row=2, padx=16, sticky="nsew")
        rodape = ttk.Frame(janela, padding=(16, 10))
        rodape.grid(row=3, sticky="ew")
        self.status = tk.StringVar(value="Pronto. O processamento é local.")
        ttk.Label(rodape, textvariable=self.status, wraplength=600).pack(side="left", fill="x", expand=True)
        self.abrir_pasta = ttk.Button(rodape, text="Abrir resultados", command=self.mostrar_resultados, state="disabled")
        self.abrir_pasta.pack(side="right")
        self.carregar_cameras()
        self.atualizar_tela()

    def carregar_cameras(self):
        anterior = self.camera.get()
        try:
            self.cameras = listar_cameras()
        except Exception as erro:
            self.cameras = {}
            self.status.set(f"Falha ao listar câmeras. {erro}")
        else:
            self.status.set("Câmeras atualizadas." if self.cameras else "Conecte uma câmera e clique em Atualizar.")
        self.camera.configure(values=tuple(self.cameras))
        self.camera.set(anterior if anterior in self.cameras else next(iter(self.cameras), ""))
        self.alternar_controles()

    def iniciar_camera(self):
        dispositivo = self.cameras.get(self.camera.get())
        if dispositivo is not None:
            self.iniciar(dispositivo=dispositivo)

    def iniciar_rodada(self):
        if not self.camera_pronta or self.nome_rodada is not None or self.parar.is_set():
            return
        nome = " ".join(self.nome_aluno.get().split())
        if not nome:
            self.status.set("Digite o nome do aluno para iniciar o desafio.")
            self.nome_aluno.focus_set()
            return
        self.nome_rodada = nome
        self.alternar_controles()
        self.status.set(f"{nome} · Acompanhe o cronômetro na prévia.")
        self.sinal_rodada.set()

    def escolher_video(self):
        arquivo = filedialog.askopenfilename(
            parent=self.janela, title="Escolher um vídeo", initialdir=boxe.PASTA.parent,
            filetypes=[("Vídeos", "*.mp4 *.mov *.avi *.mkv *.webm"), ("Todos os arquivos", "*.*")],
        )
        if arquivo:
            self.iniciar(video=Path(arquivo))

    def iniciar(self, *, dispositivo=None, video=None):
        guarda = self.guarda.get()
        self.ativo = True
        self.camera_pronta = False
        self.nome_rodada = None
        self.parar.clear()
        self.sinal_rodada.clear()
        self.resultado = None
        self.quadros.clear()
        self.foto = None
        self.tela.configure(image="", text="Carregando modelo…")
        self.status.set("Analisando vídeo…" if video else "Abrindo a câmera…")
        self.alternar_controles()
        Thread(target=self.executar, args=(guarda, dispositivo, video)).start()

    def executar(self, guarda, dispositivo, video):
        def mostrar(frame):
            if self.parar.is_set():
                raise InterruptedError
            self.quadros.append(frame)

        def concluir_rodada(rodada):
            self.mensagens.put(Retorno("Rodada concluída.", rodada=rodada))

        try:
            if video is not None:
                destino = rodar_video(video, guarda, mostrar)
                self.mensagens.put(Retorno(f"Análise concluída. Arquivos em {destino.name}.", pasta=destino, limpar=False))
            else:
                rodar_camera(dispositivo, guarda, self.parar, mostrar, self.sinal_rodada, concluir_rodada)
                self.mensagens.put(Retorno("Câmera encerrada."))
        except InterruptedError:
            self.mensagens.put(Retorno("Análise cancelada." if video else "Câmera encerrada."))
        except Exception as erro:
            self.mensagens.put(Retorno(str(erro)))

    def alternar_controles(self):
        for controle in (self.camera, self.atualizar_cameras, self.guarda, self.abrir_video):
            controle.state(["disabled" if self.ativo else "!disabled"])
        pode_abrir_camera = bool(self.cameras) and not self.ativo
        self.abrir_camera.state(["!disabled" if pode_abrir_camera else "disabled"])
        pode_jogar = self.camera_pronta and self.nome_rodada is None and not self.parar.is_set()
        self.comecar_rodada.state(["!disabled" if pode_jogar else "disabled"])
        pode_editar_nome = not self.ativo or pode_jogar
        self.nome_aluno.state(["!disabled" if pode_editar_nome else "disabled"])
        self.interromper.state(["!disabled" if self.ativo else "disabled"])
        self.abrir_pasta.state(["!disabled" if self.resultado else "disabled"])

    def atualizar_tela(self):
        if self.quadros:
            frame = self.quadros.pop()
            altura, largura = frame.shape[:2]
            escala = min(self.tela.winfo_width() / largura, self.tela.winfo_height() / altura, 1.25)
            w, h = max(1, int(largura * escala)), max(1, int(altura * escala))
            rgb = cv2.cvtColor(cv2.resize(frame, (w, h)), cv2.COLOR_BGR2RGB)
            dados = f"P6\n{w} {h}\n255\n".encode("ascii") + rgb.tobytes()
            self.foto = tk.PhotoImage(data=dados, format="PPM", master=self.janela)
            self.tela.configure(image=self.foto, text="")
            if self.status.get() == "Abrindo a câmera…":
                self.camera_pronta = True
                self.status.set("Câmera ao vivo. Preencha o nome para iniciar o desafio.")
                self.alternar_controles()

        while True:
            try:
                retorno = self.mensagens.get_nowait()
            except Empty:
                break
            if retorno.rodada is not None:
                self.concluir_rodada(retorno.rodada)
                continue
            self.ativo = False
            self.camera_pronta = False
            self.nome_rodada = None
            self.resultado = retorno.pasta
            if self.fechando:
                self.janela.destroy()
                return
            self.status.set(retorno.mensagem)
            if retorno.limpar:
                self.quadros.clear()
                self.foto = None
                self.tela.configure(image="", text="Escolha uma fonte para começar")
            self.alternar_controles()
        self.janela.after(25, self.atualizar_tela)

    def concluir_rodada(self, rodada):
        nome = self.nome_rodada
        self.ranking.registrar(nome, rodada)
        self.nome_rodada = None
        self.status.set(f"{nome} · {rodada.total_golpes} golpes. Digite o nome para a próxima rodada.")
        self.nome_aluno.state(["!disabled"])
        self.nome_aluno.delete(0, tk.END)
        self.alternar_controles()
        self.atualizar_ranking()

    def mostrar_ranking(self):
        if self.janela_ranking is None or not self.janela_ranking.winfo_exists():
            janela = tk.Toplevel(self.janela)
            janela.title(f"RAIA | Ranking do Desafio de {desafio.DURACAO_S} s")
            janela.geometry("640x440")
            janela.minsize(490, 280)
            painel = ttk.Frame(janela, padding=16)
            painel.pack(fill="both", expand=True)
            painel.columnconfigure(0, weight=1)
            painel.rowconfigure(2, weight=1)
            ttk.Label(painel, text="Ranking do Desafio", font=("TkDefaultFont", 17, "bold")).grid(row=0, sticky="w")
            self.nota_ranking = ttk.Label(painel)
            self.nota_ranking.grid(row=1, columnspan=2, sticky="w", pady=(4, 12))

            estilo = ttk.Style(janela)
            estilo.configure("Ranking.Treeview", rowheight=30, font=("TkDefaultFont", 11))
            abas = ttk.Notebook(painel)
            abas.grid(row=2, column=0, sticky="nsew")
            self.tabelas_ranking = {}
            for por_velocidade, titulo in ((False, "Mais golpes"), (True, "Golpe mais veloz")):
                aba = ttk.Frame(abas)
                abas.add(aba, text=titulo)
                colunas = (("posicao", "Pos.", 55), ("aluno", "Aluno", 240))
                if por_velocidade:
                    colunas += (("pico", "Pico (T/s)", 120), ("tipo", "Golpe", 90))
                else:
                    colunas += (("total", "Golpes", 120),)
                tabela = ttk.Treeview(aba, columns=[coluna for coluna, _, _ in colunas], show="headings",
                                       selectmode="browse",
                                       style="Ranking.Treeview")
                for coluna, cabecalho, largura in colunas:
                    tabela.heading(coluna, text=cabecalho)
                    tabela.column(coluna, width=largura, minwidth=55,
                                  anchor="w" if coluna == "aluno" else "center", stretch=coluna == "aluno")
                barra = ttk.Scrollbar(aba, orient="vertical", command=tabela.yview)
                tabela.configure(yscrollcommand=barra.set)
                barra.pack(side="right", fill="y")
                tabela.pack(side="left", fill="both", expand=True)
                self.tabelas_ranking[por_velocidade] = tabela
            ttk.Button(
                painel, text="Remover aluno",
                command=lambda: self.remover_aluno(self.tabelas_ranking[abas.index("current") == 1]),
            ).grid(row=3, sticky="e", pady=(12, 0))
            self.janela_ranking = janela

        self.atualizar_ranking()
        self.janela_ranking.deiconify()
        self.janela_ranking.lift()

    def atualizar_ranking(self):
        if self.janela_ranking is None or not self.janela_ranking.winfo_exists():
            return
        self.nota_ranking.configure(text="Cada aba mostra o melhor resultado por aluno nesta sessão.")
        for por_velocidade, tabela in self.tabelas_ranking.items():
            tabela.delete(*tabela.get_children())
            for posicao, aluno in self.ranking.classificar(por_velocidade=por_velocidade):
                if por_velocidade:
                    pico = f"{aluno.pico_vel:.2f}".replace(".", ",")
                    valores = (posicao, aluno.nome, pico, aluno.tipo_mais_veloz)
                else:
                    valores = (posicao, aluno.nome, aluno.total_golpes)
                tabela.insert("", "end", values=valores)

    def remover_aluno(self, tabela):
        selecionados = tabela.selection()
        if not selecionados:
            messagebox.showinfo("Ranking", "Selecione um aluno na classificação.", parent=self.janela_ranking)
            return
        nome = tabela.set(selecionados[0], "aluno")
        if messagebox.askyesno("Remover aluno", f"Remover {nome} das duas classificações?",
                               parent=self.janela_ranking):
            self.ranking.remover(nome)
            self.atualizar_ranking()

    def mostrar_resultados(self):
        try:
            if sys.platform == "darwin":
                subprocess.run(["/usr/bin/open", str(self.resultado)], check=True)
            else:
                os.startfile(self.resultado)
        except (OSError, subprocess.CalledProcessError) as erro:
            messagebox.showerror("Resultados", str(erro), parent=self.janela)

    def fechar(self):
        if self.ativo:
            self.fechando = True
            self.parar.set()
        else:
            self.janela.destroy()


if __name__ == "__main__":
    janela = tk.Tk()
    Painel(janela)
    janela.mainloop()
