"""Gera o MP4 com cronômetro e o PNG da tela final do desafio de boxe."""

import argparse
from contextlib import closing
from math import ceil, isfinite
from pathlib import Path
from tempfile import TemporaryDirectory

import cv2
import imageio_ffmpeg

from boxe import analisar as boxe
from boxe import cinematica, desafio


def gerar_amostra(video, saida, guarda):
    mp4 = saida / "desafio.mp4"
    if video.resolve() == mp4.resolve():
        raise ValueError("A amostra precisa ser gravada em um arquivo diferente do vídeo de entrada.")

    captura = cv2.VideoCapture(str(video))
    try:
        fps = captura.get(cv2.CAP_PROP_FPS)
        ok, frame = captura.read()
        if not ok or not isfinite(fps) or fps <= 0:
            raise ValueError(f"Não foi possível ler o vídeo ou sua taxa de quadros: {video}")

        altura, largura = frame.shape[:2]
        escala = min(1, 960 / max(altura, largura))
        tamanho = (max(2, 2 * round(largura * escala / 2)), max(2, 2 * round(altura * escala / 2)))
        render = (max(tamanho[0], cinematica.LARGURA_MINIMA),
                  tamanho[1] + cinematica.ALTURA_PAINEL + desafio.ALTURA_PAINEL)
        ult_quadro = ceil(desafio.FIM_S * fps)
        quadros_resultado = ceil(3 * fps)
        modelo = boxe.PASTA / "modelos" / "pose_landmarker_full.task"
        rodada = desafio.Rodada()
        saida.mkdir(parents=True, exist_ok=True)

        with TemporaryDirectory(dir=saida) as temporaria, closing(boxe.SessaoBoxe(modelo, guarda)) as sessao:
            pasta = Path(temporaria)
            audio = pasta / "sinais.wav"
            desafio.gravar_sinais(audio, (ult_quadro + quadros_resultado + 1) / fps)
            gravador = imageio_ffmpeg.write_frames(
                pasta / mp4.name, render, fps=fps, codec="libx264", pix_fmt_in="bgr24", macro_block_size=1,
                audio_path=str(audio), audio_codec="aac", output_params=["-movflags", "+faststart"],
            )
            with closing(gravador):
                gravador.send(None)
                for quadro in range(ult_quadro + 1):
                    if quadro > 0:
                        ok, frame = captura.read()
                        if not ok:
                            captura.set(cv2.CAP_PROP_POS_FRAMES, 0)
                            ok, frame = captura.read()
                            if not ok:
                                raise ValueError(f"Não foi possível repetir o vídeo de entrada: {video}")
                    tempo = quadro / fps
                    frame = cv2.resize(frame, tamanho, interpolation=cv2.INTER_AREA)
                    anotado = sessao.processar(frame, tempo, quadro, contar_golpes=desafio.em_andamento(tempo))
                    tela = rodada.atualizar(anotado, tempo, sessao.eventos_quadro)
                    gravador.send(tela)
                for _ in range(quadros_resultado):
                    gravador.send(tela)

            png = pasta / "resultado.png"
            png.write_bytes(cv2.imencode(".png", tela)[1].tobytes())
            (pasta / mp4.name).replace(mp4)
            png.replace(saida / png.name)
    finally:
        captura.release()

    return rodada


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path)
    parser.add_argument("--mao-frente", choices=boxe.BRACOS, required=True)
    parser.add_argument("--saida", type=Path, default=boxe.PASTA / "resultados" / "desafio-amostra")
    args = parser.parse_args()
    try:
        rodada = gerar_amostra(args.video, args.saida, args.mao_frente)
    except (OSError, ValueError) as erro:
        parser.exit(1, f"Erro: {erro}\n")
    print(rodada.resumo)
    print(args.saida.resolve())


if __name__ == "__main__":
    main()
