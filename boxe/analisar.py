"""Conta golpes retos e estima o movimento dos punhos no boxe de sombra."""

import argparse
import csv
from collections import Counter, deque
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

import cv2
import imageio_ffmpeg
import mediapipe as mp
import numpy as np

if __package__:
    from . import cinematica
else:
    import cinematica


PASTA = Path(__file__).resolve().parent
BRACOS = {"esquerda": (11, 13, 15), "direita": (12, 14, 16)}
CONFIANCA_TRAJETO = 0.20
CONFIANCA_GOLPE = 0.40
CONFIANCA_MEDIDA = 0.35
ANGULO_GUARDA = 118
ANGULO_ESTENDIDO = 144
CORES = {"esquerda": (255, 215, 65), "direita": (70, 180, 255)}


@dataclass
class Guarda:
    tempo: float
    punho: np.ndarray
    angulo: float


@dataclass(frozen=True)
class Golpe:
    tempo: float
    tipo: str
    lado: str
    quadro: int
    inicio: float
    pico_vel: float | None
    pico_acel: float | None


class DetectorDeBraco:
    """Arma na guarda, confirma na extensão e rearma após a retração."""

    def __init__(self):
        self.guarda = None
        self.punho_anterior = None
        self.trajeto = 0.0
        self.tempo_anterior = None

    def atualizar(self, tempo, pontos, visibilidade):
        """Retorna o tempo da saída da guarda quando o golpe é confirmado."""
        if self.tempo_anterior is not None and tempo - self.tempo_anterior > 0.12:
            self.guarda = None
        if pontos is None or visibilidade < CONFIANCA_TRAJETO:
            return None

        ombro, cotovelo, punho = pontos
        superior = ombro - cotovelo
        antebraco = punho - cotovelo
        norma = np.linalg.norm(superior) * np.linalg.norm(antebraco)
        if norma < 1e-6:
            return None
        angulo = np.degrees(np.arccos(np.clip(np.dot(superior, antebraco) / norma, -1, 1)))
        punho = punho - ombro
        self.tempo_anterior = tempo

        if angulo <= ANGULO_GUARDA and np.linalg.norm(punho) < 0.85:
            self.guarda = Guarda(tempo, punho, angulo)
            self.punho_anterior = punho
            self.trajeto = 0.0
            return None
        if self.guarda is None:
            return None

        duracao = tempo - self.guarda.tempo
        if duracao > 0.65:
            self.guarda = None
            return None

        self.trajeto += np.linalg.norm(punho - self.punho_anterior)
        self.punho_anterior = punho
        deslocamento = punho - self.guarda.punho
        distancia = np.linalg.norm(deslocamento)
        horizontal = np.hypot(deslocamento[0], deslocamento[2])
        avanco = np.linalg.norm(punho) - np.linalg.norm(self.guarda.punho)
        if (
            visibilidade >= CONFIANCA_GOLPE
            and angulo >= ANGULO_ESTENDIDO
            and angulo - self.guarda.angulo >= 30
            and avanco >= 0.08
            and distancia >= max(0.24, 0.9 * duracao)
            and distancia >= 0.70 * self.trajeto
            and horizontal >= 0.85 * abs(deslocamento[1])
        ):
            inicio = self.guarda.tempo
            self.guarda = None
            return inicio
        return None


def pontos_validos(landmarks, indices):
    return all(landmarks[i].visibility >= CONFIANCA_GOLPE for i in indices)


def sobrepor_pose(frame, landmarks, ativos):
    altura, largura = frame.shape[:2]
    xy = [(round(p.x * largura), round(p.y * altura)) for p in landmarks]
    for a, b in ((11, 12), (11, 23), (12, 24), (23, 24)):
        if pontos_validos(landmarks, (a, b)):
            cv2.line(frame, xy[a], xy[b], (210, 210, 210), 2, cv2.LINE_AA)
    for lado, indices in BRACOS.items():
        cor = (90, 255, 100) if lado in ativos else CORES[lado]
        for a, b in zip(indices, indices[1:]):
            if pontos_validos(landmarks, (a, b)):
                cv2.line(frame, xy[a], xy[b], cor, 3, cv2.LINE_AA)
        for i in indices:
            if pontos_validos(landmarks, (i,)):
                cv2.circle(frame, xy[i], 4, cor, -1, cv2.LINE_AA)


class SessaoBoxe:
    def __init__(self, modelo, mao_frente):
        if not modelo.is_file():
            raise ValueError(f"Modelo ausente em {modelo}. Veja os comandos do README.")
        opcoes = mp.tasks.vision.PoseLandmarkerOptions(
            base_options=mp.tasks.BaseOptions(
                model_asset_path=str(modelo), delegate=mp.tasks.BaseOptions.Delegate.CPU
            ),
            running_mode=mp.tasks.vision.RunningMode.VIDEO,
            num_poses=1,
        )
        self.pose = mp.tasks.vision.PoseLandmarker.create_from_options(opcoes)
        self.mao_frente = mao_frente
        self.tipos = {lado: "jab" if lado == mao_frente else "direto" for lado in BRACOS}
        self.ultimo_ms = -1
        self.tronco_referencia = None
        self.reiniciar()

    def reiniciar(self):
        self.detectores = {lado: DetectorDeBraco() for lado in BRACOS}
        self.contagem = Counter()
        self.recentes = {}
        self.cinematica = {lado: cinematica.CinematicaPunho() for lado in BRACOS}
        self.historico = deque()
        self.marcas = deque()
        self.eventos_quadro = []
        self.ultimo_golpe = None
        self.pose_visivel = False

    def close(self):
        self.pose.close()

    def processar(self, frame, tempo, quadro, *, contar_golpes=True, sobrepor_metricas=True):
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        self.ultimo_ms = max(self.ultimo_ms + 1, round(1000 * tempo))
        imagem = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
        resultado = self.pose.detect_for_video(imagem, self.ultimo_ms)
        landmarks = resultado.pose_landmarks[0] if resultado.pose_landmarks else None
        self.pose_visivel = landmarks is not None
        bracos = {}
        posicoes = {}
        if landmarks is not None and resultado.pose_world_landmarks:
            mundo = np.array([(p.x, p.y, p.z) for p in resultado.pose_world_landmarks[0]])
            tronco = np.linalg.norm(mundo[[11, 12]].mean(axis=0) - mundo[[23, 24]].mean(axis=0))
            tronco_valido = np.isfinite(tronco) and tronco > 0.1
            for lado, indices in BRACOS.items():
                ombro, _, punho = indices
                if min(landmarks[ombro].visibility, landmarks[punho].visibility) >= CONFIANCA_MEDIDA:
                    posicoes[lado] = mundo[punho] - mundo[ombro]
                if tronco_valido:
                    visibilidade = min(landmarks[i].visibility for i in indices)
                    bracos[lado] = mundo[list(indices)] / tronco, visibilidade
            # Usa o mesmo tronco estimado do detector, mesmo com os quadris fora do quadro.
            if self.tronco_referencia is None and posicoes and tronco_valido:
                self.tronco_referencia = tronco
            if self.tronco_referencia is not None:
                posicoes = {lado: posicao / self.tronco_referencia for lado, posicao in posicoes.items()}
            else:
                posicoes.clear()

        medidas = {lado: estimador.atualizar(tempo, posicoes.get(lado))
                   for lado, estimador in self.cinematica.items()}
        self.historico.append((tempo, medidas))
        self.eventos_quadro = []
        for lado, detector in self.detectores.items():
            pontos, visibilidade = bracos.get(lado, (None, 0.0))
            inicio = detector.atualizar(tempo, pontos, visibilidade)
            if inicio is not None and contar_golpes:
                tipo = self.tipos[lado]
                self.contagem[tipo] += 1
                self.recentes[lado] = tempo
                janela = [amostra[lado] for t, amostra in self.historico if inicio < t <= tempo]
                pico_v = max((m.velocidade for m in janela if m.velocidade is not None), default=None)
                pico_a = max((m.aceleracao for m in janela if m.aceleracao is not None), default=None)
                self.ultimo_golpe = tipo, pico_v, pico_a
                self.marcas.append((tempo, tipo, lado))
                self.eventos_quadro.append(Golpe(tempo, tipo, lado, quadro, inicio, pico_v, pico_a))

        limite = tempo - cinematica.JANELA_S
        while self.historico[0][0] < limite:
            self.historico.popleft()
        while self.marcas and self.marcas[0][0] < limite:
            self.marcas.popleft()

        ativos = [lado for lado in self.recentes if tempo - self.recentes[lado] < 0.45]
        if landmarks is not None:
            sobrepor_pose(frame, landmarks, ativos)
        if not sobrepor_metricas:
            return frame
        largura = frame.shape[1]
        cv2.rectangle(frame, (0, 0), (largura, 63), (26, 25, 25), -1)
        escala_texto = min(0.66, largura / 640)
        jabs, diretos = self.contagem["jab"], self.contagem["direto"]
        contagem = f"Jabs: {jabs}    Diretos: {diretos}"
        cv2.putText(frame, contagem, (12, 24), cv2.FONT_HERSHEY_SIMPLEX, escala_texto,
                    (255, 255, 255), 2, cv2.LINE_AA)
        rotulo = " + ".join(self.tipos[lado].upper() for lado in ativos) or "Guarda: " + self.mao_frente
        if landmarks is None:
            rotulo = "Pose indisponivel"
        cv2.putText(frame, rotulo, (12, 50), cv2.FONT_HERSHEY_SIMPLEX, escala_texto,
                    (100, 245, 160), 2, cv2.LINE_AA)
        return cinematica.compor_painel(frame, self.historico, self.marcas, self.ultimo_golpe, CORES)


def formatar_medida(valor):
    return "" if valor is None else f"{valor:.4f}"


def analisar(video, saida, modelo, mao_frente, mostrar=None):
    arquivo_video = saida / "boxe.mp4"
    if video.resolve() == arquivo_video.resolve():
        raise ValueError("O vídeo de entrada precisa ser diferente do MP4 de saída.")

    cap = cv2.VideoCapture(str(video))
    try:
        fps = cap.get(cv2.CAP_PROP_FPS)
        ok, frame = cap.read()
        if not ok or not np.isfinite(fps) or fps <= 0:
            raise ValueError(f"Não foi possível ler o vídeo ou sua taxa de quadros: {video}")
        altura, largura = frame.shape[:2]
        escala = min(1, 960 / max(altura, largura))
        tamanho = (2 * round(largura * escala / 2), 2 * round(altura * escala / 2))
        tamanho_saida = (max(tamanho[0], cinematica.LARGURA_MINIMA), tamanho[1] + cinematica.ALTURA_PAINEL)
        saida.mkdir(parents=True, exist_ok=True)
        gravador = imageio_ffmpeg.write_frames(
            arquivo_video, tamanho_saida, fps=fps, codec="libx264", pix_fmt_in="bgr24",
            macro_block_size=1, output_params=["-movflags", "+faststart"],
        )
        with (
            closing(SessaoBoxe(modelo, mao_frente)) as sessao,
            closing(gravador),
            (saida / "golpes.csv").open("w", newline="", encoding="utf-8") as arquivo_golpes,
            (saida / "movimento.csv").open("w", newline="", encoding="utf-8") as arquivo_movimento,
        ):
            golpes = csv.writer(arquivo_golpes)
            golpes.writerow(("tempo_s", "tipo", "braco", "quadro", "inicio_s", "pico_vel_t_s", "pico_acel_t_s2"))
            movimento = csv.writer(arquivo_movimento)
            movimento.writerow(("tempo_s", "quadro", "vel_esquerda_t_s", "acel_esquerda_t_s2",
                                "vel_direita_t_s", "acel_direita_t_s2"))
            gravador.send(None)
            quadro = 0
            while ok:
                frame = cv2.resize(frame, tamanho, interpolation=cv2.INTER_AREA)
                tempo = quadro / fps
                anotado = sessao.processar(frame, tempo, quadro)
                for golpe in sessao.eventos_quadro:
                    golpes.writerow((f"{golpe.tempo:.3f}", golpe.tipo, golpe.lado, golpe.quadro, f"{golpe.inicio:.3f}",
                                     formatar_medida(golpe.pico_vel), formatar_medida(golpe.pico_acel)))
                _, medidas = sessao.historico[-1]
                movimento.writerow((f"{tempo:.6f}", quadro, *(formatar_medida(valor)
                                    for lado in BRACOS for valor in medidas[lado])))
                gravador.send(anotado)
                if mostrar is not None:
                    mostrar(anotado)
                quadro += 1
                ok, frame = cap.read()
    finally:
        cap.release()

    jabs, diretos = sessao.contagem["jab"], sessao.contagem["direto"]
    print(f"{quadro} quadros | Jabs: {jabs} | Diretos: {diretos} | {saida}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path)
    parser.add_argument("--mao-frente", choices=BRACOS, required=True, help="Mão dianteira da pessoa filmada")
    parser.add_argument("--saida", type=Path, default=PASTA / "resultados")
    parser.add_argument("--modelo", type=Path, default=PASTA / "modelos" / "pose_landmarker_full.task")
    args = parser.parse_args()
    try:
        analisar(args.video, args.saida, args.modelo, args.mao_frente)
    except (OSError, ValueError) as erro:
        parser.exit(1, f"Erro: {erro}\n")


if __name__ == "__main__":
    main()
