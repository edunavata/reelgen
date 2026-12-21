from reelgen.modelos import Frase, Guion
from reelgen.tecnicas import errores_composicion, gramatica, recursos_validos, texto_tecnicas
from reelgen.visual import Visual


def frase(
    intencion: str,
    *graficos: dict[str, object],
    estrategia: str = "procedural_2d",
    transicion: str | None = None,
) -> Frase:
    visual = Visual.model_validate(
        {
            "estrategia": estrategia,
            "intencion": intencion,
            "transicion": transicion,
            "capas": [{"grafico": g} for g in graficos],
        }
    )
    return Frase(texto=intencion, visual=visual)


def torre(actual: int, transicion: str | None = None) -> Frase:
    f = frase(
        "pasos", {"tipo": "torre3d", "pisos": 4, "actual": actual}, estrategia="procedural_3d"
    )
    if f.visual and transicion:
        f.visual.transicion = transicion  # type: ignore[assignment]
    return f


def test_cada_recurso_de_la_gramatica_existe() -> None:
    validos = recursos_validos()
    for t in gramatica().tecnica:
        assert set(t.recursos) <= validos, t.id
    assert "Reglas de composición" in texto_tecnicas()


def test_un_guion_coherente_no_tiene_errores() -> None:
    g = Guion(
        titulo="t",
        concepto="un negocio se construye como un edificio",
        frases=[
            frase("cifra", {"tipo": "contador", "valor": 4, "etiqueta": "piezas"}),
            torre(1, transicion="barrido"),
            torre(2),
            frase(
                "cita",
                {"tipo": "tipografia", "lineas": ["EL LOGO, AL FINAL"]},
                transicion="destello",
            ),
        ],
    )
    assert errores_composicion(g) == []


def test_detecta_concepto_intencion_repeticion_y_torre_rota() -> None:
    cita = {"tipo": "tipografia", "lineas": ["UNO"]}
    g = Guion(
        titulo="t",
        frases=[
            frase("cifra", cita),
            frase("cita", cita),
            torre(1),
            torre(3),
            Frase(
                texto="x",
                visual=Visual.model_validate(
                    {"estrategia": "procedural_2d", "capas": [{"grafico": cita}]}
                ),
            ),
        ],
    )
    errores = " | ".join(errores_composicion(g))
    assert "falta `concepto`" in errores
    assert "intención cifra" in errores
    assert "repiten la técnica tipografia" in errores
    assert "`actual` = 2" in errores
    assert "no tiene `visual.intencion`" in errores


def test_mundos_y_gancho() -> None:
    texto = {"tipo": "tipografia", "lineas": ["UNO"]}
    tarde = Visual.model_validate(
        {
            "estrategia": "procedural_2d",
            "intencion": "cita",
            "capas": [{"grafico": texto, "desde": 0.5}],
        }
    )
    bodegon = {"tipo": "objetos3d", "objetos": [{"modelo": "cofre_oro"}]}
    g = Guion(
        titulo="t",
        concepto="c",
        frases=[
            Frase(texto="a", visual=tarde),
            frase("simbolo", bodegon, estrategia="procedural_3d"),
            torre(1, transicion="destello"),
        ],
    )
    errores = errores_composicion(g)
    assert any("desde" in e for e in errores)
    assert any("sin `transicion`" in e and "frase 2" in e for e in errores)
    assert any("3 mundos" in e for e in errores)
    # Los acentos (emoji, pegatina) no cambian de mundo y dos bodegones distintos no se repiten.
    g = Guion(
        titulo="t",
        concepto="c",
        frases=[
            frase(
                "simbolo",
                bodegon,
                {"tipo": "emoji", "emoji": "💸", "animacion": "lluvia"},
                estrategia="procedural_3d",
            ),
            frase("reaccion", {"tipo": "emoji", "emoji": "🔥"}),
            frase(
                "contraste",
                {"tipo": "objetos3d", "objetos": [{"modelo": "sofa"}]},
                estrategia="procedural_3d",
            ),
        ],
    )
    assert errores_composicion(g) == []
