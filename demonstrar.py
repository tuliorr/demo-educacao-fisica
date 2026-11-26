"""Painel de boxe por câmera ao vivo."""

import sys
import tkinter as tk
from collections import deque
from contextlib import ExitStack
from queue import Empty, SimpleQueue
from threading import Event, Thread
from time import perf_counter
from tkinter import messagebox, ttk

import cv2
import sounddevice

from boxe import analisar as boxe
from boxe import desafio
from boxe.painel import AZUL, CARTAO, FUNDO, SUAVE, TEXTO, QuadroAoVivo, Visualizacao


MODELO_BOXE = boxe.PASTA / "modelos" / "pose_landmarker_full.task"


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
                tempo_rodada = None
                if rodada is not None:
                    tempo_rodada = desafio.FIM_S if inicio_rodada is None else captura - inicio_rodada
                contar_golpes = rodada is None or desafio.em_andamento(tempo_rodada)
                frame = sessao.processar(frame, captura - inicio, quadro, contar_golpes=contar_golpes,
                                         sobrepor_metricas=False)
                mais_veloz = None
                if rodada is not None:
                    rodada.registrar(tempo_rodada, sessao.eventos_quadro)
                    if rodada.pico_vel is not None:
                        mais_veloz = rodada.tipo_mais_veloz, rodada.pico_vel
                mostrar(QuadroAoVivo(frame, tuple(sessao.historico), tuple(sessao.marcas),
                                    sessao.contagem["jab"], sessao.contagem["direto"], sessao.ultimo_golpe,
                                    sessao.pose_visivel, tempo_rodada, mais_veloz))
                if inicio_rodada is not None and tempo_rodada >= desafio.FIM_S:
                    inicio_rodada = None
                    concluir_rodada(rodada)
                quadro += 1
    finally:
        cap.release()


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
        self.nome_rodada = None
        self.ranking = desafio.Ranking()
        self.janela_ranking = None
        self.cameras = {}

        janela.title("RAIA | Boxe de sombra")
        janela.configure(bg=FUNDO)
        largura_tela, altura_tela = janela.winfo_screenwidth(), janela.winfo_screenheight()
        largura = min(1240, int(largura_tela * 0.94))
        altura = min(760, int(altura_tela * 0.87))
        janela.geometry(f"{largura}x{altura}+{(largura_tela - largura) // 2}+{max(8, (altura_tela - altura) // 3)}")
        janela.minsize(min(780, largura), min(500, altura))
        janela.columnconfigure(0, weight=1)
        janela.rowconfigure(2, weight=1)
        janela.protocol("WM_DELETE_WINDOW", self.fechar)

        estilo = ttk.Style(janela)
        estilo.theme_use("clam")
        for nome, fundo, texto, realce in (
            ("Controle.TButton", CARTAO, TEXTO, "#30445a"),
            ("Acao.TButton", AZUL, FUNDO, "#b5ebff"),
        ):
            estilo.configure(nome, background=fundo, foreground=texto, bordercolor="#46586d",
                             lightcolor=fundo, darkcolor=fundo, padding=(9, 5), font=("TkDefaultFont", 10, "bold"))
            estilo.map(nome, background=[("disabled", "#202b39"), ("active", realce)],
                       foreground=[("disabled", "#8797ab")])
        for nome in ("Controle.TEntry", "Controle.TCombobox"):
            estilo.configure(nome, fieldbackground=CARTAO, background=CARTAO, foreground=TEXTO,
                             bordercolor="#46586d", lightcolor=CARTAO, darkcolor=CARTAO, arrowcolor=AZUL,
                             insertcolor=TEXTO, padding=(5, 4))
            estilo.map(nome, fieldbackground=[("readonly", CARTAO), ("disabled", CARTAO)],
                       foreground=[("disabled", "#a2b1c2")])

        cabecalho = tk.Frame(janela, bg=FUNDO)
        cabecalho.grid(row=0, sticky="ew", padx=16, pady=(10, 6))
        tk.Label(cabecalho, text="Boxe de sombra", bg=FUNDO, fg=TEXTO,
                 font=("TkDefaultFont", 20, "bold")).pack(side="left")
        self.abrir_ranking = ttk.Button(cabecalho, text="Ranking", command=self.mostrar_ranking,
                                       style="Controle.TButton")
        self.abrir_ranking.pack(side="right")
        self.comecar_rodada = ttk.Button(cabecalho, text=f"Desafio de {desafio.DURACAO_S} s",
                                       command=self.iniciar_rodada, style="Acao.TButton", state="disabled")
        self.comecar_rodada.pack(side="right", padx=(6, 8))
        self.nome_aluno = ttk.Entry(cabecalho, width=18, style="Controle.TEntry")
        self.nome_aluno.pack(side="right")
        tk.Label(cabecalho, text="Aluno", bg=FUNDO, fg=SUAVE).pack(side="right", padx=(8, 5))

        controles = tk.Frame(janela, bg=FUNDO)
        controles.grid(row=1, sticky="ew", padx=16, pady=(0, 10))
        controles.columnconfigure(1, weight=1)
        tk.Label(controles, text="Câmera", bg=FUNDO, fg=SUAVE).grid(row=0, column=0, padx=(0, 5))
        self.camera = ttk.Combobox(controles, state="readonly", width=18, style="Controle.TCombobox")
        self.camera.grid(row=0, column=1, sticky="ew", padx=(0, 6))
        self.atualizar_cameras = ttk.Button(controles, text="Atualizar", command=self.carregar_cameras,
                                           style="Controle.TButton")
        self.atualizar_cameras.grid(row=0, column=2, padx=(0, 12))
        tk.Label(controles, text="Mão dianteira", bg=FUNDO, fg=SUAVE).grid(row=0, column=3, padx=(0, 5))
        self.guarda = ttk.Combobox(controles, values=tuple(boxe.BRACOS), state="readonly", width=8,
                                 style="Controle.TCombobox")
        self.guarda.set("esquerda")
        self.guarda.grid(row=0, column=4, padx=(0, 10))
        self.abrir_camera = ttk.Button(controles, text="Ativar câmera", command=self.iniciar_camera,
                                      style="Acao.TButton")
        self.abrir_camera.grid(row=0, column=5, padx=(0, 6))
        self.interromper = ttk.Button(controles, text="Parar", command=self.parar.set,
                                     style="Controle.TButton", state="disabled")
        self.interromper.grid(row=0, column=6)

        self.visualizacao = Visualizacao(janela)
        self.visualizacao.grid(row=2, padx=16, sticky="nsew")
        self.status = tk.StringVar()
        tk.Label(janela, textvariable=self.status, bg=FUNDO, fg=SUAVE, anchor="w",
                 font=("TkDefaultFont", 10)).grid(row=3, padx=16, pady=(6, 8), sticky="ew")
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
        if dispositivo is None or self.ativo:
            return
        guarda = self.guarda.get()
        self.ativo = True
        self.camera_pronta = False
        self.nome_rodada = None
        self.parar.clear()
        self.sinal_rodada.clear()
        self.quadros.clear()
        self.visualizacao.limpar("Abrindo a câmera…")
        self.status.set("Abrindo a câmera…")
        self.alternar_controles()
        Thread(target=self.executar, args=(guarda, dispositivo)).start()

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

    def executar(self, guarda, dispositivo):
        def mostrar(quadro):
            if self.parar.is_set():
                raise InterruptedError
            self.quadros.append(quadro)

        mensagem = "Câmera encerrada."
        try:
            rodar_camera(dispositivo, guarda, self.parar, mostrar, self.sinal_rodada, self.mensagens.put)
        except InterruptedError:
            pass
        except Exception as erro:
            mensagem = str(erro)
        self.mensagens.put(mensagem)

    def alternar_controles(self):
        for controle in (self.camera, self.atualizar_cameras, self.guarda):
            controle.state(["disabled" if self.ativo else "!disabled"])
        pode_abrir_camera = bool(self.cameras) and not self.ativo
        self.abrir_camera.state(["!disabled" if pode_abrir_camera else "disabled"])
        pode_jogar = self.camera_pronta and self.nome_rodada is None and not self.parar.is_set()
        self.comecar_rodada.state(["!disabled" if pode_jogar else "disabled"])
        pode_editar_nome = not self.ativo or pode_jogar
        self.nome_aluno.state(["!disabled" if pode_editar_nome else "disabled"])
        self.interromper.state(["!disabled" if self.ativo else "disabled"])

    def atualizar_tela(self):
        if self.quadros:
            self.visualizacao.atualizar(self.quadros.pop())
            if not self.camera_pronta:
                self.camera_pronta = True
                self.status.set("Enquadre uma pessoa com os dois braços visíveis.")
                self.alternar_controles()

        while True:
            try:
                retorno = self.mensagens.get_nowait()
            except Empty:
                break
            if isinstance(retorno, desafio.Rodada):
                self.concluir_rodada(retorno)
                continue
            self.ativo = False
            self.camera_pronta = False
            self.nome_rodada = None
            if self.fechando:
                self.janela.destroy()
                return
            self.status.set(retorno)
            self.quadros.clear()
            self.visualizacao.limpar()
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
