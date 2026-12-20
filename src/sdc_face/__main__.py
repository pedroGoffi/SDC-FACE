"""CLI do SDC FACE."""

import argparse

from rich.console import Console

from .expressions import EXPRESSION_NAMES
from .terminal import print_expression, run_demo
from .stream import run_stream
from .face import export_png
from .api import serve


def main() -> None:
    parser = argparse.ArgumentParser(description="Renderiza a UI facial da SDC")
    parser.add_argument("--expression", choices=EXPRESSION_NAMES, default="cyn")
    parser.add_argument("--demo", action="store_true", help="modo interativo: Espaço troca a expressão, q sai")
    parser.add_argument("--stream", action="store_true", help="recebe eventos JSONL pela entrada padrão")
    parser.add_argument("--serve", action="store_true", help="inicia a API HTTP v1")
    parser.add_argument("--host", default="127.0.0.1", help="endereço da API HTTP (padrão: localhost)")
    parser.add_argument("--port", type=int, default=8765, help="porta da API HTTP (padrão: 8765)")
    parser.add_argument("--cors-origin", help="origem autorizada para acesso por navegador")
    parser.add_argument("--blink", action="store_true", help="renderiza os olhos fechados")
    parser.add_argument("--list", action="store_true", help="lista as expressões disponíveis")
    parser.add_argument("--say", default="", help="fala exibida acima do rosto")
    parser.add_argument("--yaw", type=float, default=0.0, help="rotação horizontal da cabeça em graus (-180 a 180)")
    parser.add_argument("--pitch", type=float, default=0.0, help="rotação vertical da cabeça em graus")
    parser.add_argument("--mouth-open", type=float, default=0.0, help="abertura da boca para fala (0 a 1)")
    parser.add_argument("--export-png", metavar="ARQUIVO", help="renderiza uma imagem 1024x640 em PNG")
    parser.add_argument("--terminal-size", choices=("128x80", "160x96"), default="128x80",
                        help="resolução RGB do terminal: 128x80 ou 160x96 (janela larga)")
    args = parser.parse_args()
    size = tuple(int(part) for part in args.terminal_size.split("x"))
    console = Console()
    if args.list:
        console.print("Expressões: " + ", ".join(EXPRESSION_NAMES))
    elif args.serve:
        serve(args.host, args.port, args.cors_origin)
    elif args.export_png:
        export_png(args.export_png, args.expression, yaw=args.yaw, pitch=args.pitch, mouth_open=args.mouth_open)
        console.print(f"Imagem salva em {args.export_png}")
    elif args.stream:
        run_stream(console, size)
    elif args.demo:
        run_demo(console, args.say, size)
    else:
        print_expression(console, args.expression, args.blink, args.say, args.yaw, args.pitch, args.mouth_open, size)


if __name__ == "__main__":
    main()
