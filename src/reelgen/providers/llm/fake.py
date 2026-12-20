"""LLM falso para --dry-run: un guion fijo valido y una revision que no rehace nada."""

import json
from pathlib import Path

from ...costes import Coste
from ..base import Completado

# (texto, imagen, personaje, lugar, animacion)
FRASES = [
    ("¿Sabías que el pulpo tiene tres corazones?", "extreme close-up of an octopus eye", True, "arrecife", None),
    ("Dos bombean sangre solo a las branquias.", "octopus breathing on a rocky reef", True, "arrecife", "the octopus gills pulse slowly"),
    ("El tercero la envía al resto del cuerpo.", "octopus mantle seen from the side", True, "arrecife", None),
    ("Y esa sangre no es roja, es azul, porque usa cobre para llevar el oxígeno.", "swirling deep blue liquid in dark water", False, "mar", None),
    ("Dos tercios de sus neuronas están en los brazos.", "octopus arm curling around a shell", True, "arrecife", None),
    ("Cuando nada, el corazón principal deja de latir.", "octopus swimming in open blue water", True, "mar", "the octopus jets away through the water"),
    ("Por eso prefiere arrastrarse: nadar lo agota.", "octopus crawling over the sandy sea floor", True, "arrecife", None),
]  # fmt: skip


class FakeLLM:
    nombre = "fake"

    def __init__(self, **_: object) -> None:
        pass

    def completar(self, sistema: str, usuario: str, imagen: Path | None = None) -> Completado:
        if imagen is not None:  # revision de la hoja de imagenes: todo bien
            return Completado(texto=json.dumps({"rehacer": []}), coste=Coste())
        guion = {
            "titulo": usuario.strip()[:60] or "Guion de prueba",
            "titular": "TRES CORAZONES",
            "personaje": "a common octopus with reddish-brown mottled skin and large golden eyes",
            "frases": [
                {"texto": t, "imagen": i, "personaje": p, "lugar": lu, "animacion": a}
                for t, i, p, lu, a in FRASES
            ],
            "clave": ["corazones"],
            "musica": "curioso",
            "descripcion": "Guion de prueba (dry-run).",
            "hashtags": ["#curiosidades"],
        }
        return Completado(texto=json.dumps(guion, ensure_ascii=False), coste=Coste())
