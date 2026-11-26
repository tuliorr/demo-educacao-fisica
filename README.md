# Boxe de sombra no RAIA

O painel usa o MediaPipe para rastrear a pose, detectar jabs e diretos pelo movimento do punho e pela extensão do cotovelo, e estimar a velocidade do punho em comprimentos de tronco por segundo (`T/s`). A análise roda localmente em CPU.

## Instalar e abrir

Use **Python 3.11 de 64 bits com Tcl/Tk** e internet para a instalação. Abra o terminal **na pasta `demo-educacao-fisica/`**, onde estão `demonstrar.py` e os scripts abaixo.

O primeiro comando cria `.venv`, instala as dependências e baixa o modelo. Depois de instalar, execute só a segunda linha para abrir o painel.

**Windows (Git Bash, com `python` no `PATH`)**

```bash
bash setup-windows.sh
.venv/Scripts/python.exe demonstrar.py
```

**macOS 13 ou superior (Terminal, com `python3.11` no `PATH`)**

```bash
bash setup-mac.sh
.venv/bin/python demonstrar.py
```

## Usar o painel

Selecione a **Mão dianteira** da pessoa filmada. O painel classifica o golpe da mão dianteira como jab e o da traseira como direto.

- **Vídeo gravado.** Clique em **Escolher vídeo…**. Ao final, **Abrir resultados** leva ao MP4 com pose e gráficos e aos CSVs de golpes e movimento, salvos em `boxe/resultados/`.
- **Ao vivo.** Selecione a câmera e clique em **Ativar câmera**. Use **Atualizar** se precisar recarregar a lista. No Mac, o iPhone aparece como opção quando a Câmera de Continuidade está disponível. [Configuração da Apple](https://support.apple.com/pt-br/102546)
- **Desafio.** Com a câmera ativa, digite o nome do aluno e clique em **Desafio de 20 s**. A rodada começa após 3 segundos de contagem regressiva. O ranking da sessão guarda a melhor marca de cada aluno em **Mais golpes** e **Golpe mais veloz**.

Para gerar a amostra em vídeo, acrescente `--amostra` ao comando de instalação. O MP4 e a imagem do resultado ficam em `boxe/resultados/desafio-amostra/`. [Clipe de KoolShooters no Pexels](https://www.pexels.com/video/a-woman-punching-in-the-air-9943940/)
