"""LLM falso para --dry-run: devuelve siempre un guion fijo valido."""

import json
from typing import Any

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


# plan por escena del storyboard falso: (escenario, personaje, plano, camara, parallax)
PLANES = [
    ("arrecife", True, "primer_plano", "push_in", False),
    ("arrecife", True, "medio", "pan_lateral", True),
    ("", True, "detalle", "estatico", False),
    ("mar_abierto", False, "general", "pull_out", True),
    ("", True, "detalle", "push_in", False),
    ("mar_abierto", True, "general", "pan_lateral", True),
    ("arrecife", True, "medio", "push_in", True),
    ("arrecife", True, "medio", "estatico", False),
    ("mar_abierto", True, "general", "pull_out", True),
    ("arrecife", True, "primer_plano", "push_in", False),
]


def storyboard() -> dict[str, Any]:
    return {
        "personaje": {
            "nombre": "Pulpo",
            "descripcion": "a common octopus with reddish-brown mottled skin and large golden eyes",
        },
        "escenarios": [
            {"id": "arrecife", "descripcion": "a rocky coral reef with soft light rays from above"},
            {"id": "mar_abierto", "descripcion": "deep open blue ocean with drifting particles"},
        ],
        "estilo": ESTILO,
        "escenas": [
            {"que_pasa": t, "que_se_ve": p, "escenario": e, "personaje": pj, "plano": pl,
             "camara": c, "motivo": "prueba", "parallax": px, "animo": ANIMOS[i],
             **EXTRAS.get(i, {})}
            for i, ((t, p, _), (e, pj, pl, c, px)) in enumerate(zip(ESCENAS, PLANES, strict=True))
        ],
    }  # fmt: skip


ANIMOS = ["asombro", "curiosidad", "curiosidad", "misterio", "asombro", "intriga",
          "asombro", "diversion", "calma", "asombro"]  # fmt: skip
# recursos del storyboard falso: un cartel en el gancho y una lista escrita (escenas desde 0)
EXTRAS: dict[int, dict[str, Any]] = {
    0: {"carteles": [{"texto": "3 CORAZONES", "palabra": "corazones"}]},
    4: {"animacion": {"plantilla": "lista_escrita", "lineas": ["cobre", "no hierro", "oxigeno"]}},
}


class FakeLLM:
    nombre = "fake"

    def __init__(self, **_: object) -> None:
        pass

    def completar(self, sistema: str, usuario: str) -> Completado:
        if usuario.lstrip().startswith("{") and '"tarea": "edicion"' in usuario:
            return Completado(texto=self._edicion(usuario), coste=Coste())
        if usuario.lstrip().startswith("{") and '"tarea": "' in usuario:
            return Completado(texto=self._etapa(json.loads(usuario)), coste=Coste())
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

    @staticmethod
    def _etapa(datos: dict[str, Any]) -> str:
        """Etapas del guion: premisas (elige la primera), storyboard (el del pulpo), critica
        (prefiere el ultimo candidato) y pulido (devuelve el guion tal cual)."""
        if datos["tarea"] == "premisas":
            premisas = [{"premisa": f"angulo {i} de la idea", "gancho": "..."} for i in range(1, 9)]
            return json.dumps({"premisas": premisas, "elegida": 1, "motivo": "la primera"})
        if datos["tarea"] == "storyboard":
            return json.dumps(storyboard(), ensure_ascii=False)
        if datos["tarea"] == "critica":
            notas = [
                {"candidato": c["candidato"], "comentario": "prueba"}
                | dict.fromkeys(
                    ("gancho", "enganche", "sorpresa", "variedad", "ritmo", "remate", "coherencia"),
                    5 + c["candidato"],
                )
                for c in datos["candidatos"]
            ]
            return json.dumps({"puntuaciones": notas})
        return json.dumps(datos["guion"], ensure_ascii=False)  # pulido

    @staticmethod
    def _edicion(usuario: str) -> str:
        """Edicion valida y sobria: re-enganche, un whoosh y un golpe de zoom, solo si respetan el
        inicio libre y la separacion minima (leidos de la propia entrada)."""
        datos, _ = json.JSONDecoder().raw_decode(usuario)  # tras un error, hay texto detras
        escenas, pals, pres = datos["escenas"], datos["palabras"], datos["presupuestos"]
        movs = ["zoom_in", "pan_der", "zoom_out", "pan_izq", "pan_arriba"]
        eventos: list[dict[str, object]] = []

        def poner(tipo: str, palabra: int, motivo: str) -> None:
            t = pals[palabra][2]
            libres = all(
                abs(t - pals[v["palabra"]][2]) >= pres["separacion_min_s"] for v in eventos
            )
            if t >= pres["inicio_libre_s"] and libres:
                eventos.append({"tipo": tipo, "palabra": palabra, "motivo": motivo})

        rg = datos["reenganche"]
        if 1 < rg <= len(escenas):
            poner("transicion", escenas[rg - 1]["palabra_inicio"], "re-enganche de la mitad")
        if len(escenas) > 3 and rg != 3:
            poner("whoosh", escenas[2]["palabra_inicio"], "primer giro del guion")
        poner("golpe_zoom", len(pals) - 8, "revelacion final del reel")
        musica = (
            {"musica": {"archivo": datos["musica"][0]["archivo"], "motivo": "primera del catalogo"}}
            if datos.get("musica")
            else {}
        )
        return json.dumps(
            {
                "escenas": [
                    {"escena": e["escena"], "movimiento": movs[i % 5], "intensidad": "suave"}
                    for i, e in enumerate(escenas)
                ],
                "eventos": sorted(eventos, key=lambda v: v["palabra"]),
                **musica,
            },
            ensure_ascii=False,
        )
