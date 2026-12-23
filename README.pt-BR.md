<h1 align="center">ElectronBot v2</h1>

<div align="center">

[English](README.md) · **Português (Brasil)**

<i>O minirrobô de mesa criado por <a href="https://github.com/peng-zhihui">peng-zhihui (稚晖君)</a>, levado adiante: programas para Windows e Linux, firmware em Zephyr, placas em KiCad e testes para tudo isso.</i>

<br>

<img src="4.CAD-Model/animation/electronbot.gif" width="480" alt="O robô se desmonta, é montado peça por peça com as suas placas e depois move as seis juntas">

<i>A montagem e as seis juntas, a partir do modelo CAD original e das placas em KiCad desta versão (<a href="4.CAD-Model/README.md#animation">como foi feito</a>, <a href="4.CAD-Model/animation/electronbot.mp4">vídeo</a>)</i>

</div>

---

## O projeto original

**O ElectronBot foi criado por [peng-zhihui (稚晖君)](https://github.com/peng-zhihui)**: a ideia, a mecânica, a eletrônica, o firmware e os programas. Tudo foi compartilhado como código aberto, e é graças a isso que este repositório existe:

> **[github.com/peng-zhihui/ElectronBot](https://github.com/peng-zhihui/ElectronBot)** · vídeo no [YouTube](https://www.youtube.com/watch?v=F29vrvUwqS4) e no [bilibili](https://www.bilibili.com/video/BV1ka411b76m/) · GPL-3.0

Este repositório continua esse trabalho. Ele guarda todo o histórico Git do original, e os arquivos originais estão em [`legacy/`](legacy/), sem edição, com o README original em [chinês](legacy/README.md) e em [inglês](legacy/enREADME.md). Se você gostou do robô, dê uma estrela ao original.

Estas pessoas contribuíram com o original, e o trabalho delas também está nele:

| Quem | O quê |
|---|---|
| [gyxkgz](https://github.com/gyxkgz) (Guo Yaoxin) | O firmware menor dos servos, com a biblioteca LL da STM32, e suas correções |
| [dbgba](https://github.com/dbgba) | O pacote de AutoHotkey, com as demonstrações |
| [jinsonli](https://github.com/jinsonli) | A ferramenta de ajuste dos servos (ServoToolKit) e a [versão com voz](https://github.com/jinsonli/ElectronBot-Voice) |
| [imliubo](https://github.com/imliubo) | O Electron Studio para Linux |
| [eagleanurag](https://github.com/eagleanurag) (Anurag Pandey) | O README em inglês |
| [leazer](https://github.com/leazer) | A tabela dos comandos I2C dos servos |
| [oooooohmygosh](https://space.bilibili.com/38053181) | As animações de emoji |
| [数码甲鱼的简单生活](https://space.bilibili.com/1668139036) e [绿荫阿广](https://space.bilibili.com/25228512) | Os tutoriais de montagem em vídeo |

## O que esta versão acrescenta

| | ElectronBot original | Esta versão (v2) |
|---|---|---|
| **Computador** | O SDK controla o robô a partir do Windows | Windows 10/11 e Linux |
| **Driver no Windows** | Instalado à mão, com a verificação de assinatura de drivers do Windows desligada | O Windows instala sozinho, com o firmware desta versão |
| **Biblioteca para PC (SDK)** | DLLs em C++ que precisam do OpenCV e do driver libusb-win32 | Uma biblioteca pequena em C, sobre a libusb-1.0, com versão para Python e ferramenta de linha de comando. Mantém as chamadas `AHK_*` do original e sabe emular o robô |
| **Webcam** | Uma demonstração que põe o seu rosto no visor do robô e acena | Um programa que vira o robô para seguir você, mostra olhos animados e cria uma câmera virtual para videochamadas |
| **Firmware da cabeça** | STM32 HAL e FreeRTOS | Zephyr, com o mesmo protocolo USB. Um servo que para de responder não trava mais o visor nem o USB |
| **Atualizar o firmware** | Com um gravador (ST-Link) ligado à placa | [Pelo cabo USB](2.Firmware/electronbot-zephyr/README.md#a-new-firmware-over-usb), no Studio ou na linha de comando. Se o novo não funcionar, o robô volta ao que tinha. O gravador só é necessário na primeira vez |
| **Imitar você** | Uma demonstração para AutoHotkey, com um programa de gestos à parte: quatro gestos | [O robô faz o que você faz](3.Software/mimic/), a partir de uma câmera comum: braços, corpo, cabeça e a expressão do seu rosto |
| **Voz** | Uma demonstração para AutoHotkey, com o reconhecimento de fala do Windows | [Um assistente](3.Software/voice-assistant/) em português e inglês, que ouve e fala no próprio computador, com ou sem um modelo de linguagem |
| **O computador** | Demonstrações para AutoHotkey: mensagens do WeChat, mostrar uma expressão quando o robô é ligado | [Ele reage](3.Software/pc-events/): dança com a música, avisa de notificações e reuniões, dorme quando você sai, comemora quando um comando termina bem |
| **A casa e o celular** | Uma demonstração para AutoHotkey que aperta um interruptor inteligente, com um relé numa porta serial | O robô no [Home Assistant](3.Software/home-assistant/), para as automações; e um QR code que abre o Studio [no celular](3.Software/studio/README.md#from-the-phone) |
| **Sentidos** | A placa do peito tem um sensor de gestos e um de movimento, que o firmware não usa | [Ele percebe](2.Firmware/electronbot-zephyr/README.md#what-it-notices) a mão que passa ou acena, e quando alguém o levanta, sacode ou põe na mesa. Olha para a mão, acena de volta e fica tonto |
| **Sem o computador** | O visor espera um programa no PC. O encaixe de cartão microSD não é usado | [Um rosto próprio](2.Firmware/electronbot-zephyr/README.md#on-its-own), que pisca, olha para a sua mão e dorme; e as suas imagens, GIFs e vídeos, que o Studio manda pelo cabo USB para o cartão |
| **Proteção do robô** | As juntas pulam para onde o PC mandar e ficam lá para sempre | O [firmware](2.Firmware/electronbot-zephyr/README.md#protecting-the-robot) limita a velocidade, abre o braço levantado para não bater na cabeça, para de forçar quando algo impede uma junta e descansa quando o programa do PC some |
| **Firmware dos servos** | Para o STM32F042, em versões HAL e LL | O original continua valendo; há uma versão em Zephyr como referência para um chip maior |
| **Placas** | Altium Designer e arquivos Gerber | Também em KiCad 10, que é gratuito: as mesmas ligações e trilhas, [imagens em 3D](1.Hardware/kicad/README.md#in-3d), STEP e GLB |
| **Mecânica** | O modelo CAD (STEP e Fusion 360) | Também 17 peças prontas para imprimir, com a lista do que comprar, e a animação acima |
| **Estúdio de animação** | Electron Studio, em Unity | [ElectronBot Studio](3.Software/studio/), no navegador: o robô em 3D, 18 expressões, movimentos para tocar, criar e gravar, e uma API para outros programas. Roda no seu computador, ou [num servidor](3.Software/studio/README.md#on-a-server) para todos os navegadores da casa |
| **Testes** | Um teste do visor, feito à mão com o robô | 530 testes em Python, 121 testes de firmware em hardware emulado e 24 testes da biblioteca, rodando num único contêiner Docker que publica um relatório |
| **Guias** | README em chinês e em inglês | Instalação e calibração no Windows e no Linux, arquitetura, protocolo USB e a situação de cada parte |

> **Esta versão ainda não rodou num robô de verdade.** Tudo o que está na coluna dela foi conferido com testes e emulação. O arquivo `STATUS.md` de cada pasta diz o que ainda depende do hardware.

## Experimente

**Sem o robô**, no Windows ou no Linux. O [Studio](3.Software/studio/): um robô emulado em 3D, no navegador, para mover e animar.

![ElectronBot Studio: pegando o robô pelo braço, mudando a expressão, tocando um movimento e vendo o mecanismo por dentro](3.Software/studio/studio.webp)

```bash
cd 3.Software/studio
pip install -r requirements.txt
python studio.py
```

O programa da webcam, que segue uma pessoa numa sala emulada:

```bash
cd 3.Software/webcam-follow
pip install -r requirements.txt
python models/fetch.py                          # o modelo do detector de rostos (230 KB)
python main.py --sim --preview --no-vcam
```

**Com o robô:** o guia [`6.Tests/bring-up/SETUP.md`](6.Tests/bring-up/SETUP.md) (em inglês) vai do firmware aos servos calibrados, no Windows 10/11 ou no Linux.

## O que tem em cada pasta

[`legacy/`](legacy/) é o projeto original, e nada nele é editado. Todo o resto é o trabalho desta versão, nas mesmas pastas numeradas. A única exceção é a [`LICENSE`](LICENSE), que é a do original e vale para o repositório inteiro.

| Pasta | O que é | O que já foi conferido |
|---|---|---|
| [`1.Hardware/kicad/`](1.Hardware/kicad/) | As cinco placas convertidas do Altium para o KiCad 10, com as ferramentas de conversão, e [em 3D](1.Hardware/kicad/README.md#in-3d) | As ligações batem 1:1 com os esquemas do Altium; nenhuma trilha faltando; toda peça tem modelo 3D |
| [`1.Hardware/servodrive-v2/`](1.Hardware/servodrive-v2/) | Estudo de uma placa de junta com um chip que comporte um RTOS | n/a |
| [`2.Firmware/electronbot-zephyr/`](2.Firmware/electronbot-zephyr/) | O firmware da cabeça (STM32F405) em Zephyr. Os programas feitos para o robô original continuam funcionando | Compila; 110 testes com visor, servos, sensores, cartão microSD, memória flash e PC emulados; inicia no Renode, com e sem cartão, e troca de firmware nele |
| [`2.Firmware/servodrive-zephyr/`](2.Firmware/servodrive-zephyr/) | Um firmware de servo em Zephyr, para a `nucleo_g431rb` (o STM32F042 da placa é pequeno demais para o Zephyr) | Compila; 11 testes em malha fechada em hardware emulado |
| [`3.Software/electronbot-sdk/`](3.Software/electronbot-sdk/) | A biblioteca para PC: C sobre a libusb-1.0, versão para Python, ferramenta de linha de comando e um robô emulado | Compila com Visual Studio, MinGW-w64 e GCC e passa nos testes, no Windows 10 e no Linux |
| [`3.Software/home-assistant/`](3.Software/home-assistant/) | O robô no Home Assistant, por MQTT: mensagens, expressões, movimentos, juntas e a tela dele | 50 testes, com o Mosquitto; um Home Assistant 2026.4 de verdade |
| [`3.Software/pc-events/`](3.Software/pc-events/) | Reagir ao computador: música, notificações, reuniões, comandos | 32 testes, com músicas de ritmo conhecido, no Windows 10 e no Linux |
| [`3.Software/studio/`](3.Software/studio/) | O Studio: o robô em 3D no navegador, as expressões e os movimentos dele, e uma API para outros programas | 127 testes, com o robô emulado, no Windows 10 e no Linux; a página usada no Chrome, também a partir de um servidor |
| [`3.Software/mimic/`](3.Software/mimic/) | O robô imita você: a sua pose e o seu rosto, a partir de uma câmera | 16 testes, com uma pessoa desenhada de ângulos conhecidos, no Windows 10 e no Linux |
| [`3.Software/voice-assistant/`](3.Software/voice-assistant/) | Conversar com o robô | 54 testes; comandos de uma voz sintética entendidos 97 vezes em 100, no Windows 10 |
| [`3.Software/webcam-follow/`](3.Software/webcam-follow/) | A webcam que segue o seu rosto, com um emulador do robô | 114 testes e uma execução completa com o emulador, no Windows 10 e no Linux |
| [`4.CAD-Model/`](4.CAD-Model/) | A [animação](4.CAD-Model/README.md#animation) e o kit de peças para impressão 3D (STL, com nomes em inglês) | Os movimentos batem com as faixas do firmware e com o modelo CAD; toda peça do kit é uma malha fechada, pronta para imprimir |
| [`5.Docs/`](5.Docs/) | Análise do original, roteiro e planos | n/a |
| [`6.Tests/bring-up/`](6.Tests/bring-up/) | A primeira ligação do robô e o `check_robot.py`, que testa a comunicação | O teste passa com o robô emulado, no Windows 10 e no Linux |
| [`6.Tests/ci/`](6.Tests/ci/) | Compilação, testes, cobertura e emulação de tudo o que está acima, num contêiner Docker que publica um relatório em HTML | Todas as etapas passam |

## Testes

Tudo o que dá para conferir sem o robô roda em [`6.Tests/ci/`](6.Tests/ci/README.md): um contêiner Docker com o Zephyr 4.5.1, o SDK dele e o Renode.

| Etapa | O que roda | Último resultado |
|---|---|---|
| `sdk` | A biblioteca para PC, compilada para Linux e testada, e depois compilada para Windows x64 | 24 testes passam; 98% das linhas cobertas |
| `python` | `pytest` em `2.Firmware`, `3.Software`, `4.CAD-Model` e `6.Tests/bring-up` | 526 testes passam e 4 são pulados; 94% das linhas cobertas |
| `webcam` | O programa da webcam controlando o robô emulado durante uma visita de 14 s | O rosto é achado em todos os 345 quadros em que a pessoa aparece, e nunca quando não há ninguém |
| `zephyr` | O firmware com visor, servos, sensores, cartão microSD, memória flash e PC emulados (Twister, `native_sim`) | 121 testes passam; 96% das linhas do firmware cobertas |
| `builds` | O firmware para as placas reais, e o arquivo de atualização da cabeça | Cabeça: 175 KB de flash, mais 27 KB do bootloader; servo: 55 KB |
| `renode` | O firmware da cabeça e o bootloader num STM32F405 emulado: com cartão microSD, sem cartão e trocando de firmware | 15 testes passam |

Os testes em Python também rodam sem o contêiner, a partir da raiz do repositório:

```bash
python -m pytest 2.Firmware 3.Software 4.CAD-Model 6.Tests/bring-up -q
```

Alguns são pulados quando falta o que eles usam: a exportação do CAD, o modelo YuNet, os rastreadores do pacote contrib do OpenCV ou a biblioteca para PC (os testes da webcam a compilam quando há CMake e um compilador C).

Ainda depende do hardware: gravar o firmware, atualizá-lo pelo cabo, a primeira conexão USB (o Windows instalar o driver sozinho) e tudo o que passa por USB, SPI, I2C, memória flash ou servos de verdade. No robô, os testes de aceitação são o `electronbot-cli`, o programa da webcam e o `Sample.exe` original.

## Documentação

Os documentos estão em inglês.

| Documento | O que tem |
|---|---|
| [Análise da arquitetura](5.Docs/architecture-analysis.md) | O projeto original inteiro: hardware, firmware, programas para PC e protocolo |
| [Roteiro](5.Docs/roadmap.md) | O plano em fases, os riscos e em que ponto está cada fase |
| [Plano da webcam](5.Docs/phase-1-webcam-follow.md) | Como foi planejada a webcam que segue o rosto |
| [Recomendações ao original](5.Docs/recommendations-upstream.md) | Sugestões construtivas para o projeto original |
| [Trazer novidades do original](5.Docs/merging-upstream.md) | Como incorporar aqui o que surgir de novo no original |

Os PDFs ao lado dos três primeiros são de antes de o original ir para `legacy/` e de correções posteriores: vale o que está nos arquivos Markdown.

O trabalho novo deste repositório (código, documentação, comentários e nomes de arquivos) é em inglês. Esta página é a versão em português do [README](README.md).

## Licença

GPL-3.0, a licença do original: veja [LICENSE](LICENSE). Os direitos do ElectronBot original são de peng-zhihui e de quem contribuiu com ele; o que esta versão acrescenta é compartilhado nos mesmos termos.
