"""Ningun subproceso hereda la terminal: ffmpeg la deja en modo raw (el Enter llega como ^M).

Solo el editor de `--revisar` la hereda, a proposito (marcado con "hereda stdin" en su linea).
"""

import ast
import subprocess
from pathlib import Path
from typing import Any

import pytest

from reelgen import pipeline
from reelgen.config import Secretos, cargar

SRC = Path(__file__).resolve().parents[1] / "src" / "reelgen"
LLAMADAS = {"run", "Popen", "call", "check_call", "check_output"}


def _llamadas_a_subprocess() -> list[tuple[Path, int, ast.Call]]:
    out = []
    for f in sorted(SRC.rglob("*.py")):
        for n in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            if (
                isinstance(n, ast.Call)
                and isinstance(n.func, ast.Attribute)
                and isinstance(n.func.value, ast.Name)
                and n.func.value.id == "subprocess"
                and n.func.attr in LLAMADAS
            ):
                out.append((f, n.lineno, n))
    return out


def test_ningun_subprocess_hereda_stdin() -> None:
    llamadas = _llamadas_a_subprocess()
    assert len(llamadas) >= 8  # el AST encuentra las llamadas (ffmpeg, ffprobe, claude, wl-copy...)
    malas = []
    for f, linea, c in llamadas:
        claves = {k.arg for k in c.keywords}
        if "stdin" in claves or "input" in claves:  # input= abre una tuberia: tampoco hereda
            continue
        if "hereda stdin" in f.read_text(encoding="utf-8").splitlines()[linea - 1]:
            continue
        malas.append(f"{f.relative_to(SRC)}:{linea}")
    assert not malas, f"subprocess sin stdin=subprocess.DEVNULL: {malas}"


def test_todo_ffmpeg_lleva_nostdin() -> None:
    sin = []
    for f in sorted(SRC.rglob("*.py")):
        for n in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            if isinstance(n, ast.List) and n.elts and isinstance(n.elts[0], ast.Constant):
                valores = [e.value for e in n.elts if isinstance(e, ast.Constant)]
                if valores[0] == "ffmpeg" and "-nostdin" not in valores:
                    sin.append(f"{f.relative_to(SRC)}:{n.lineno}")
    assert not sin, f"ffmpeg sin -nostdin: {sin}"


def test_un_dry_run_no_pasa_la_terminal_a_ningun_proceso(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    vistos: list[tuple[str, Any]] = []
    run, popen = subprocess.run, subprocess.Popen

    def espia_run(cmd: Any, *a: Any, **kw: Any) -> Any:
        vistos.append((str(cmd[0]), kw.get("stdin", "input" in kw or None)))
        return run(cmd, *a, **kw)

    def espia_popen(cmd: Any, *a: Any, **kw: Any) -> Any:
        vistos.append((str(cmd[0]), kw.get("stdin")))
        return popen(cmd, *a, **kw)

    monkeypatch.setattr(subprocess, "run", espia_run)
    monkeypatch.setattr(subprocess, "Popen", espia_popen)
    cli = {
        s: {"proveedor": "fake"}
        for s in ("guion", "voz", "subtitulos", "edicion", "imagenes", "profundidad")
    }
    cli["montaje"] = {"ancho": 270, "alto": 480}
    carpeta = pipeline.nueva_carpeta("los pulpos tienen tres corazones", cli, base=tmp_path)
    cfg = cargar(cli=cli, carpeta_video=carpeta).cfg
    pipeline.ejecutar(pipeline.contexto(carpeta, cfg, Secretos(), interactivo=False, verboso=False))
    assert {p for p, _ in vistos} >= {"ffmpeg", "ffprobe"}
    heredan = [p for p, stdin in vistos if stdin is None]
    assert not heredan, heredan
