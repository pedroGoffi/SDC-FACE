# SDC FACE

Módulo de rosto expressivo da SDC. Uma cabeça 3D simplificada é amostrada por
pixel e projetada no terminal com `rich`. Cada caractere `▀` representa dois
pixels RGB. O mesmo frame pode futuramente alimentar uma matriz LED.
O visual da CYN usa carcaça branca, franja clara, duas caudas baixas presas,
laço preto, adorno de criada, visor negro e olhos amarelos. As
[20 referências do episódio 5 e a análise visual](REFERENCIAS_CYN.md) documentam
as decisões de aparência.

![Prévia do rosto robótico da Cyn](docs/cyn-preview.png)

As expressões agora alteram pálpebras, sobrancelhas, forma dos olhos e abertura
da boca. A [comparação lado a lado](docs/cyn-expressions.png) mostra nove estados.

## Executar

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e .

sdc-face --expression neutral
sdc-face --demo
sdc-face --list
```

### Windows (Python 3.14)

No PowerShell, dentro da pasta do projeto:

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
python -m pytest -q
python -m sdc_face --expression cyn
```

Se o PowerShell bloquear a ativação do ambiente, execute uma vez:

```powershell
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
```

Também é possível executar sem ativar o ambiente:

```powershell
.\.venv\Scripts\python.exe -m sdc_face --expression cyn
```

O projeto não depende de Linux, Bash ou comandos externos: a API, o terminal e
a geração de PNG usam apenas a biblioteca padrão do Python e o pacote `rich`.

No demo, o rosto olha até 26° para cada lado, pisca sozinho e muda automaticamente
de expressão a cada 1,2 segundo, sem quadros de transição. Use `Espaço`
ou `N` para trocar na hora,
`B` para piscar e `Q` para sair.

```bash
sdc-face --expression angry
sdc-face --expression predator --blink
sdc-face --expression cyn --say "SDC online. Posso ajudar?"
sdc-face --expression cyn --yaw 35 --pitch -8
sdc-face --expression cyn --say "Olá!" --mouth-open 1
sdc-face --expression cyn --export-png cyn-1024.png
sdc-face --demo --terminal-size 160x96
```

Expressões disponíveis: `neutral`, `happy`, `sad`, `angry`, `suspicious`,
`surprised`, `sleepy`, `love`, `glitch`, `predator`, `cyn`, `cyn_happy`,
`cyn_mad`, `cyn_uwu`, `cyn_glitch`, `cyn_anxious`, `cyn_curious`,
`cyn_determined` e `cyn_speaking`.

`--export-png` gera uma imagem real de 1024×640 pixels; o terminal usa 128×80
pixels para manter a animação responsiva. A exportação recusa sobrescrever um
arquivo existente: escolha outro nome para uma nova amostra.
`--terminal-size 160x96` usa 160 colunas por 48 linhas de pixels coloridos no
próprio terminal; abra uma janela com pelo menos 166 colunas para vê-la inteira.
No demo, cada troca de expressão substitui diretamente o frame anterior.

## Arquitetura

- `expressions.py`: catálogo de expressões, sem Rich e sem I/O.
- `face.py`: superfície 3D, material, luz, olhos, boca e rasterizador 128×80.
- `terminal.py`: apresentação Rich e modo demo.
- `stream.py`: eventos recebidos enquanto a Llama ou a voz produz saída.
- `api.py`: API HTTP v1 para integrações locais e futuras telas.
- `__main__.py`: CLI.

Use `--say` para colocar uma fala acima do rosto; esse mesmo campo poderá ser
ligado depois ao motor de voz/conversa da SDC. `--mouth-open` controla a abertura
da boca (0 a 1); o demo a anima enquanto houver texto em `--say`.

`--yaw` gira a cabeça horizontalmente em graus e `--pitch` inclina verticalmente.
Ao virar de costas, os elementos faciais são ocultados pela oclusão do modelo.

## Fala em tempo real

`sdc-face --stream` lê uma mensagem JSON por linha da entrada padrão:

```json
{"type":"expression","value":"cyn_curious"}
{"type":"token","text":"Olá, "}
{"type":"token","text":"Pedro!"}
{"type":"audio_level","value":0.7}
{"type":"audio_level","value":0.0}
{"type":"yaw","value":12}
{"type":"pitch","value":-4}
{"type":"blink","value":true}
{"type":"done"}
```

Envie cada token imediatamente e mantenha a janela do rosto aberta durante a
geração. O renderer limita a atualização visual a 12 quadros/s; a leitura de
tokens continua em outra thread. Quando um sintetizador de voz estiver conectado,
envie o nível de áudio (0 a 1) em intervalos curtos para sincronizar a boca.
Sem áudio, a boca pulsa enquanto chegam tokens de texto; isso é apenas uma
prévia visual, não sincronização labial real.

Um adaptador para Ollama ou llama.cpp pode converter os chunks do stream HTTP
em eventos `token`, escolher a expressão e enviar `done` ao terminar.

Para portar para LED, implemente um adaptador que consuma `FaceFrame.cells`.
Cada célula contém o caractere, a cor lógica e o papel (`eye`, `mouth`, etc.),
sem precisar interpretar ANSI.

## API HTTP v1

Inicie o servidor local:

```bash
sdc-face --serve
```

O endereço padrão é `127.0.0.1:8765`. Use `--host`, `--port` e, caso uma
interface web em outra origem precise acessá-lo, `--cors-origin`.
O contrato OpenAPI está em `GET /v1/openapi.json`.

| Método e rota | Uso |
| --- | --- |
| `GET /v1/health` | disponibilidade e versão |
| `GET /v1/capabilities` | expressões, eventos e formatos |
| `GET /v1/state` | estado atual e revisão |
| `PATCH /v1/state` | atualiza expressão, fala, olhar, rotação, piscar e boca |
| `POST /v1/events` | recebe tokens, fala, expressão, áudio, `done` e `reset` |
| `GET /v1/events/stream` | estados por Server-Sent Events, com ID de revisão |
| `GET /v1/frame.png` | PNG do estado atual; aceita `width` e `height` |
| `GET /v1/frame.json` | matriz de células RGB e papéis para terminal/LED |

Exemplo de integração de fala:

```bash
curl -X PATCH http://127.0.0.1:8765/v1/state \
  -H 'Content-Type: application/json' \
  -d '{"expression":"cyn_curious","yaw":12,"speech":"Olá!"}'

curl -X POST http://127.0.0.1:8765/v1/events \
  -H 'Content-Type: application/json' \
  -d '{"type":"audio_level","value":0.7}'

curl http://127.0.0.1:8765/v1/frame.png?width=512\&height=320 -o rosto.png
```

`audio_level` varia de 0 a 1 e passa a controlar a abertura da boca. Envie
`null` para voltar ao valor de `mouth_open`. Tokens de LLM chegam como
`{"type":"token","text":"..."}`; `done` encerra a fala e `reset` restaura
o estado inicial. Atualizações inválidas retornam erro JSON e não alteram o
estado. O servidor mantém estado em memória, compartilhado entre clientes,
e começa a atender apenas em localhost.
