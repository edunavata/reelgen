"""LLM falso para --dry-run: devuelve siempre un guion fijo valido."""

import json

from ...costes import Coste
from ..base import Completado

ESCENAS = [
    (
        "¿Sabías que el pulpo tiene tres corazones?",
        "extreme close-up of an octopus eye staring at the camera",
    ),
    (
        "Dos bombean sangre solo a las branquias.",
        "octopus breathing on a rocky reef, soft light rays",
    ),
    (
        "El tercero la envía al resto del cuerpo.",
        "octopus mantle seen from the side, translucent skin",
    ),
    (
        "Y esa sangre no es roja, es azul.",
        "swirling deep blue liquid in dark water, bioluminescent glow",
    ),
    (
        "Porque usa cobre, no hierro, para llevar el oxígeno.",
        "octopus skin with blue iridescent texture, macro",
    ),
    (
        "Cuando nada, el corazón principal deja de latir.",
        "octopus swimming in open blue water, tentacles trailing",
    ),
    (
        "Por eso nadar le agota y prefiere arrastrarse.",
        "octopus crawling slowly over the sandy sea floor",
    ),
    (
        "Pero lo más loco está en sus brazos.",
        "close-up of octopus arm with suckers curling around a shell",
    ),
    (
        "Dos tercios de sus neuronas están ahí, no en la cabeza.",
        "octopus arms exploring rocks in different directions",
    ),
    (
        "Cada brazo puede tocar, saborear y decidir casi solo.",
        "octopus seen from above spreading its eight arms",
    ),
    ("Así que sí, el pulpo tiene tres corazones.", "octopus eye staring at the camera, mysterious"),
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
            "gancho": ESCENAS[0][0],
            "estilo": ESTILO,
            "escenas": [{"texto": t, "prompt": p} for t, p in ESCENAS],
            "descripcion": "Guion de prueba (dry-run).",
            "hashtags": ["#curiosidades"],
        }
        return Completado(texto=json.dumps(guion, ensure_ascii=False), coste=Coste())
