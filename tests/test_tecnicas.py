from reelgen.modelos import Frase, Guion
from reelgen.tecnicas import errores_composicion, gramatica, recursos_validos, texto_tecnicas
from reelgen.visual import Visual


def frase(intencion: str, *graficos: dict[str, object], estrategia: str = "procedural_2d") -> Frase:
    visual = Visual.model_validate(
        {
            "estrategia": estrategia,
            "intencion": intencion,
            "capas": [{"grafico": g} for g in graficos],
        }
    )
    return Frase(texto=intencion, visual=visual)


def torre(actual: int) -> Frase:
    return frase(
        "pasos", {"tipo": "torre3d", "pisos": 4, "actual": actual}, estrategia="procedural_3d"
    )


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
            torre(1),
            torre(2),
            frase("cita", {"tipo": "tipografia", "lineas": ["EL LOGO, AL FINAL"]}),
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
