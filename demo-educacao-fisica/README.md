# Boxe de sombra no RAIA

Painel local para contar jabs e diretos, visualizar a pose e acompanhar o movimento dos punhos. O **Desafio de 20 s** usa a câmera e mantém a classificação da turma durante a sessão do painel.

## Instalar e abrir

Use **Python 3.11 de 64 bits com Tcl/Tk**. Os scripts criam `.venv`, instalam as dependências e baixam o modelo pré-treinado do MediaPipe. A instalação requer internet. A análise roda localmente em CPU.

**Windows** · Abra o Git Bash na raiz do RAIA com o Python do Windows disponível no `PATH`.

```bash
cd demo-educacao-fisica
bash setup-windows.sh
.venv/Scripts/python.exe demonstrar.py
```

**macOS** · Abra o Terminal na raiz do RAIA. Use macOS 13 ou superior e Python nativo da arquitetura do Mac (Apple Silicon ou Intel).

```bash
cd demo-educacao-fisica
bash setup-mac.sh
.venv/bin/python demonstrar.py
```

Se o Python estiver fora do `PATH`, informe seu executável com `RAIA_PYTHON="/caminho/python3.11" bash setup-mac.sh` ou use a mesma variável no script do Windows.

## Usar no workshop

1. Selecione em **Mão dianteira** a esquerda ou direita da pessoa filmada. O detector chama o golpe reto da mão dianteira de jab e o da traseira de direto.
2. Para um arquivo, clique em **Escolher vídeo…**. Use **Abrir resultados** ao final.
3. Para a sessão ao vivo, conecte o dispositivo, clique em **Atualizar**, selecione-o pelo nome e clique em **Ativar câmera**. Funciona com webcam, câmera USB e outros dispositivos de vídeo que o sistema disponibiliza ao aplicativo.
4. Com a imagem ao vivo, enquadre o aluno, digite o nome e clique em **Desafio de 20 s**. O botão inicia a contagem regressiva de 3 segundos e depois o cronômetro da rodada. O painel conta os jabs e diretos detectados durante os 20 segundos e sinaliza a largada com som quando há saída de áudio.
5. No final, o resultado aparece sobre a imagem e a câmera continua ativa. Digite o nome do próximo aluno e clique em **Desafio de 20 s** para começar outra rodada. Clique em **Parar** para desligar a câmera.

O resultado mostra o total de golpes e o pico de velocidade do golpe mais rápido. Abra **Ranking** para ver as duas classificações, **Mais golpes** e **Golpe mais veloz**. Cada aluno pode competir mais de uma vez. Vale a melhor marca em cada categoria e resultados iguais dividem a posição. Para excluir uma entrada de teste, selecione o aluno em uma das abas, clique em **Remover aluno** e confirme. A remoção vale para as duas categorias. O ranking fica em memória até o painel ser fechado.

### Usar o iPhone como câmera no Mac

Ative **Câmera de Continuidade** no iPhone em **Ajustes → Geral → AirPlay e Continuidade**. Use a mesma Conta Apple com autenticação de dois fatores nos dois dispositivos. Mantenha Wi‑Fi e Bluetooth ligados e o iPhone bloqueado, estável e na horizontal. Também é possível conectar por USB e autorizar o Mac no iPhone. Use USB se estiver projetando com AirPlay. [Requisitos e instruções da Apple](https://support.apple.com/pt-br/102546)

Clique em **Atualizar** no painel e selecione o dispositivo com o nome do iPhone. Autorize o acesso à câmera se o macOS solicitar. Se a câmera estiver ausente, confira o menu **Vídeo** do FaceTime, feche o FaceTime e atualize a lista no painel.

## Arquivos gerados

| Entrada | Resultado |
| --- | --- |
| **Escolher vídeo…** | `boxe/resultados/demo-…/boxe.mp4` com pose, contadores e gráficos. `golpes.csv` com tipo, instantes e picos por golpe. `movimento.csv` com velocidade e aceleração por quadro. |
| **Ativar câmera** e **Desafio de 20 s** | Prévia ao vivo, resultado ao final de cada rodada e ranking em memória. |
| **Amostra do Desafio** | `boxe/resultados/desafio-amostra/desafio.mp4` com contagem regressiva e cronômetro, e `resultado.png` com a tela final. |

O MediaPipe estima os pontos 3D do tronco e dos braços. As curvas mostram os últimos 4 s de velocidade e aceleração de cada punho em relação ao ombro. A unidade `T` é o comprimento do tronco estimado pelo modelo. As marcas verticais indicam golpes detectados. Quando faltam amostras, um traço fino pode ligar medidas válidas separadas por até 250 ms. Intervalos maiores ficam em branco. [MediaPipe Pose Landmarker](https://developers.google.com/edge/mediapipe/solutions/vision/pose_landmarker?tab=Python)

O pico de cada golpe é a maior velocidade estimada do punho entre o início e a confirmação do golpe, em comprimentos de tronco por segundo (`T/s`). Um golpe confirmado ainda entra no total quando a imagem não permite estimar sua velocidade.

## Amostra e uso pelo terminal

A amostra do **Desafio de 20 s** repete um clipe de boxe de sombra de KoolShooters para preencher a rodada. Passe `--amostra` ao script de instalação para baixar o clipe e gerar o MP4 e o PNG. Os arquivos de vídeo ficam locais. [Vídeo original](https://www.pexels.com/video/a-woman-punching-in-the-air-9943940/) · [Termos do Pexels](https://www.pexels.com/terms-of-service/)

No macOS, rode os comandos abaixo dentro de `demo-educacao-fisica`. No Git Bash, substitua `.venv/bin/python` por `.venv/Scripts/python.exe`.

```bash
# Obter a amostra depois da instalação
.venv/bin/python preparar.py --amostra

# Analisar seu vídeo em MP4 ou MOV
.venv/bin/python boxe/analisar.py "/caminho/meu-video.mov" --mao-frente esquerda --saida boxe/resultados/minha-analise

# Gerar uma rodada de demonstração a partir do seu vídeo
.venv/bin/python amostra_desafio.py "/caminho/meu-video.mov" --mao-frente esquerda --saida boxe/resultados/meu-desafio
```
