"""Baixa o modelo do boxe e, sob demanda, prepara a amostra do Desafio."""

import argparse
import hashlib
import os
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

import imageio_ffmpeg


PASTA = Path(__file__).resolve().parent / "boxe"
MODELO = PASTA / "modelos" / "pose_landmarker_full.task"
MODELO_URL = "https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_full/float16/1/pose_landmarker_full.task"
MODELO_SHA256 = "5134a3aad27a58b93da0088d431f366da362b44e3ccfbe3462b3827a839011b1"
EXEMPLO = PASTA / "exemplo.mp4"
EXEMPLO_URL = "https://www.pexels.com/download/video/9943940/"


def baixar(url, destino):
    comando = "curl.exe" if os.name == "nt" else "curl"
    subprocess.run([
        comando, "--fail", "--location", "--silent", "--show-error", "--retry", "2",
        "--connect-timeout", "15", "--max-time", "120", "--output", str(destino), url,
    ], check=True)


def verificar_modelo(arquivo):
    with arquivo.open("rb") as dados:
        return hashlib.file_digest(dados, "sha256").hexdigest() == MODELO_SHA256


def preparar_modelo():
    if MODELO.is_file() and verificar_modelo(MODELO):
        return
    MODELO.parent.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=MODELO.parent) as temporaria:
        modelo = Path(temporaria) / MODELO.name
        baixar(MODELO_URL, modelo)
        if not verificar_modelo(modelo):
            raise ValueError("O SHA-256 do modelo baixado difere do esperado.")
        modelo.replace(MODELO)


def preparar_amostra():
    from amostra_desafio import gerar_amostra

    if not EXEMPLO.is_file():
        with TemporaryDirectory(dir=PASTA) as temporaria:
            pasta = Path(temporaria)
            original, recorte = pasta / "original.mp4", pasta / "recorte.mp4"
            baixar(EXEMPLO_URL, original)
            filtros = "trim=start_frame=108:end_frame=282,crop=iw*0.55:ih*0.94:iw*0.18:0,scale=-2:720,setpts=N/(24*TB)"
            subprocess.run([
                imageio_ffmpeg.get_ffmpeg_exe(), "-hide_banner", "-loglevel", "error",
                "-i", str(original), "-vf", filtros, "-r", "24", "-an", "-c:v", "libx264",
                "-preset", "fast", "-crf", "18", "-movflags", "+faststart", str(recorte),
            ], check=True)
            recorte.replace(EXEMPLO)

    saida = PASTA / "resultados" / "desafio-amostra"
    rodada = gerar_amostra(EXEMPLO, saida, "esquerda")
    print(rodada.resumo)
    print(saida)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--amostra", action="store_true", help="Baixa o vídeo e gera a amostra do Desafio.")
    args = parser.parse_args()
    try:
        preparar_modelo()
        print(f"Modelo pronto em {MODELO}")
        if args.amostra:
            preparar_amostra()
    except (OSError, ValueError, subprocess.CalledProcessError) as erro:
        parser.exit(1, f"Erro ao preparar o boxe: {erro}\n")
