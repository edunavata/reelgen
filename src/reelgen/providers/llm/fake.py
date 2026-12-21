"""LLM falso para --dry-run: un guion fijo valido y una revision que no rehace nada."""

import json
from pathlib import Path

from ...config import Config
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

    def __init__(self, *, cfg: Config | None = None, **_: object) -> None:
        self.procedural = cfg is not None and cfg.guion.visual != "clasico"

    def completar(self, sistema: str, usuario: str, imagen: Path | None = None) -> Completado:
        if imagen is not None:  # revision de la hoja de imagenes: todo bien
            return Completado(texto=json.dumps({"rehacer": []}), coste=Coste())
        frases = []
        for i, (texto, imagen_plano, personaje, lugar, animacion) in enumerate(FRASES):
            frase: dict[str, object] = {
                "texto": texto,
                "imagen": imagen_plano,
                "personaje": personaje,
                "lugar": lugar,
                "animacion": animacion,
            }
            if self.procedural:
                # Alterna dos técnicas para cumplir la gramática visual (prompts/tecnicas.toml).
                grafico: dict[str, object] = (
                    {"tipo": "tipografia", "lineas": [texto.split()[0]]} if i % 2 == 0
                    else {"tipo": "contador", "valor": i + 1, "etiqueta": texto.split()[0]}
                )  # fmt: skip
                frase.update(imagen="", personaje=False, animacion=None, visual={
                    "estrategia": "procedural_2d", "intencion": "cita" if i % 2 == 0 else "cifra",
                    "capas": [{"grafico": grafico}],
                })  # fmt: skip
            frases.append(frase)
        guion = {
            "titulo": usuario.strip()[:60] or "Guion de prueba",
            "titular": "TRES CORAZONES",
            "concepto": "un corazón que se triplica" if self.procedural else "",
            "personaje": None
            if self.procedural
            else "a common octopus with reddish-brown mottled skin and large golden eyes",
            "frases": frases,
            "clave": ["corazones"],
            "musica": "curioso",
            "descripcion": "Guion de prueba (dry-run).",
            "hashtags": ["#curiosidades"],
        }
        return Completado(texto=json.dumps(guion, ensure_ascii=False), coste=Coste())
