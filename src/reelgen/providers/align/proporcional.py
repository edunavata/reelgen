"""Alineador local y aproximado: reparte las palabras por caracteres sobre los tramos con voz
(los silencios se detectan en el audio). Sin red ni claves; tambien sirve para --dry-run."""

from pathlib import Path

from ...ffmpeg import duracion, silencios
from ...modelos import Palabra
from ..base import Alineacion


def repartir(texto: str, tramos: list[tuple[float, float]]) -> list[Palabra]:
    ws = texto.split()
    total_voz = sum(b - a for a, b in tramos)
    pesos = [len(w) + 1 for w in ws]
    escala = total_voz / sum(pesos)
    out, k, t = [], 0, tramos[0][0]
    for w, p in zip(ws, pesos, strict=True):
        d = p * escala
        while k + 1 < len(tramos) and t >= tramos[k][1] - 1e-6:  # salta el silencio
            k += 1
            t = tramos[k][0]
        fin = min(t + d, tramos[k][1])
        out.append(Palabra(w=w, ini=round(t, 3), fin=round(fin, 3)))
        t = fin
    return out


class Proporcional:
    nombre = "proporcional"

    def __init__(self, **_: object) -> None:
        pass

    def alinear(self, audio: Path, texto: str) -> Alineacion:
        total = duracion(audio)
        tramos, t = [], 0.0
        for a, b in silencios(audio, 0.25):
            if a > t:
                tramos.append((t, a))
            t = b
        if total > t:
            tramos.append((t, total))
        return Alineacion(palabras=repartir(texto, tramos or [(0.0, total)]))
