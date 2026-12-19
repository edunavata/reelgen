"""LLM falso para --dry-run: devuelve siempre un guion fijo valido."""

import json

from ...costes import Coste
from ..base import Completado

ESCENAS = [
    (
        "¿Sabías que el pulpo tiene tres corazones?",
        "extreme close-up of an octopus eye staring at the camera",
        ["corazones"],
    ),
    (
        "Dos bombean sangre solo a las branquias.",
        "octopus breathing on a rocky reef, soft light rays",
        ["branquias"],
    ),
    (
        "El tercero la envía al resto del cuerpo.",
        "octopus mantle seen from the side, translucent skin",
        ["tercero"],
    ),
    (
        "Y esa sangre no es roja, es azul.",
        "swirling deep blue liquid in dark water, bioluminescent glow",
        ["azul"],
    ),
    (
        "Porque usa cobre, no hierro, para llevar el oxígeno.",
        "octopus skin with blue iridescent texture, macro",
        ["cobre"],
    ),
    (
        "Pero espera, que esto no es lo más raro.",
        "octopus swimming in open blue water, tentacles trailing",
        ["espera", "raro"],
    ),
    (
        "Dos tercios de sus neuronas están en los brazos.",
        "close-up of octopus arm with suckers curling around a shell",
        ["neuronas"],
    ),
    (
        "Cada brazo puede tocar, saborear y decidir casi solo.",
        "octopus arms exploring rocks in different directions",
        ["brazo"],
    ),
    (
        "Cuando nada, el corazón principal deja de latir.",
        "octopus crawling slowly over the sandy sea floor",
        ["nada"],
    ),
    (
        "Así que sí, el pulpo tiene tres corazones.",
        "octopus eye staring at the camera, mysterious",
        ["corazones"],
    ),
]
ESTILO = (
    "photorealistic underwater wildlife photo, dramatic cinematic lighting, deep blue ocean, "
    "vertical composition, no text, no letters"
)


class FakeLLM:
    nombre = "fake"

    def __init__(self, **_: object) -> None:
        pass

    def completar(self, sistema: str, usuario: str) -> Completado:
        guion = {
            "titulo": usuario.strip()[:60] or "Guion de prueba",
            "titular": "TRES CORAZONES",
            "gancho": ESCENAS[0][0],
            "reenganche": 6,
            "estilo": ESTILO,
            "escenas": [{"texto": t, "prompt": p, "enfasis": e} for t, p, e in ESCENAS],
            "descripcion": "Guion de prueba (dry-run).",
            "hashtags": ["#curiosidades"],
        }
        return Completado(texto=json.dumps(guion, ensure_ascii=False), coste=Coste())
