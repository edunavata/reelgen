import json
import logging
from pathlib import Path

import pytest
from pydantic import ValidationError

from reelgen import piezas, pipeline
from reelgen.config import Config, GuionCfg, ImagenesCfg, Secretos
from reelgen.costes import EVENTOS, Coste, leer_eventos
from reelgen.direccion import copiar_recursos, errores_direccion, inventario
from reelgen.errores import ConfigError
from reelgen.modelos import Frase, Guion, Meta, Palabra
from reelgen.pasos import montaje
from reelgen.pasos.base import Contexto
from reelgen.visual import RecursoVisual, Visual


def contador() -> Visual:
    return Visual.model_validate(
        {
            "estrategia": "procedural_2d",
            "capas": [{"grafico": {"tipo": "contador", "valor": 7, "etiqueta": "Táperes"}}],
        }
    )


def contexto_local(tmp_path: Path) -> Contexto:
    guion = Guion(
        titulo="Local", frases=[Frase(texto=t, visual=contador()) for t in ("Uno", "Dos", "Tres")]
    )
    (tmp_path / "guion.json").write_text(guion.model_dump_json(), encoding="utf-8")
    (tmp_path / "idea.txt").write_text("Local", encoding="utf-8")
    (tmp_path / "palabras.json").write_text(
        json.dumps(
            [
                Palabra(w=t, ini=i, fin=i + 0.9).model_dump()
                for i, t in enumerate(("Uno", "Dos", "Tres"))
            ]
        ),
        encoding="utf-8",
    )
    return Contexto(
        Config(guion=GuionCfg(visual="local"), imagenes=ImagenesCfg(proveedor="openrouter")),
        Secretos(),
        tmp_path,
        logging.getLogger("test_visual"),
    )


def test_local_omite_proveedores_y_versiona_los_planos(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ctx = contexto_local(tmp_path)
    assert (
        pipeline.calcular_plan(
            ctx, [pipeline.PasoPersonaje(), pipeline.PasoImagenes(), pipeline.PasoAnimacion()]
        ).coste_usd
        == 0
    )
    assert pipeline.PasoPersonaje().run(ctx).usd == 0
    assert pipeline.PasoImagenes().run(ctx).usd == 0
    assert not list(tmp_path.glob("img_*"))
    assert not list(tmp_path.glob("personaje.*"))
    assert not pipeline.PasoAnimacion().pedidos(ctx)

    generadas = []

    def render_escena(ctx: Contexto, props: dict, destino: Path, *, webgl: bool) -> Coste:
        destino.write_text(str(len(generadas)), encoding="utf-8")
        generadas.append(props)
        return Coste()

    monkeypatch.setattr(montaje, "renderizar_escena", render_escena)
    montaje.materializar_planos(ctx, montaje.construir_props(ctx))
    assert len(generadas) == 3 and all(g["plano"]["desde"] == 0 for g in generadas)
    montaje.materializar_planos(ctx, montaje.construir_props(ctx))
    assert len(generadas) == 3

    assert piezas.parsear("escena:02", admitir_pasos=True) == "escena:2"
    assert piezas.marcar_para_rehacer(tmp_path, ctx.meta, "escena:2") == []
    montaje.materializar_planos(ctx, montaje.construir_props(ctx))
    assert len(generadas) == 4 and len(Meta.leer(tmp_path).visuales) == 3
    eventos = list(leer_eventos(ctx.ruta(EVENTOS)))
    assert [e.escena for e in eventos if e.proveedor == "remotion" and e.tipo == "proveedor"] == [
        1,
        2,
        3,
        2,
    ]
    assert eventos[-1].componentes == {"contador": 1}


def test_montaje_hibrido_incorpora_dos_medios_sin_pedir_imagen(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ctx = contexto_local(tmp_path)
    carpeta = tmp_path / "recursos"
    carpeta.mkdir()
    for nombre in ("cocina.png", "video.mp4"):
        (carpeta / nombre).touch()
    plan = contador().model_dump()
    plan.update(
        estrategia="hibrida",
        medio={"tipo": "imagen", "archivo": "recursos/cocina.png"},
        inserto={"tipo": "video", "archivo": "recursos/video.mp4"},
    )
    escena = Visual.model_validate(plan)
    guion = ctx.guion()
    guion.frases[0].visual = escena
    ctx.ruta("guion.json").write_text(guion.model_dump_json(), encoding="utf-8")
    monkeypatch.setattr(montaje, "duracion", lambda _: 0.5)

    assert not guion.frases[0].requiere_imagen
    assert not errores_direccion(guion, ctx.cfg, tmp_path)
    plano = montaje.construir_props(ctx)["planos"][0]
    assert plano["img"] == "recursos/cocina.png"
    assert plano["visual"]["inserto"]["archivo"] == "recursos/video.mp4"
    assert plano["bucleInserto"] == 15
    with pytest.raises(ValidationError):
        RecursoVisual(tipo="imagen", archivo="../cocina.png")
    (carpeta / "fuera.png").symlink_to(tmp_path.parent / "fuera.png")
    with pytest.raises(ConfigError):
        RecursoVisual(tipo="imagen", archivo="recursos/fuera.png").resolver(tmp_path)


def test_presupuesto_mixto_rechaza_un_plan_fuera_del_limite(tmp_path: Path) -> None:
    cfg = Config(guion=GuionCfg(visual="mixto", presupuesto_visual_usd=0.01))
    g = Guion(
        titulo="Prueba",
        frases=[Frase(texto="Imagen", imagen="A book", visual=Visual(estrategia="camara"))],
    )
    assert any("supera el presupuesto" in e for e in errores_direccion(g, cfg, tmp_path))
    with pytest.raises(ValidationError, match="campo|Extra inputs"):
        Visual.model_validate(
            {
                "estrategia": "procedural_2d",
                "capas": [
                    {"grafico": {"tipo": "contador", "valor": 7, "etiqueta": "a", "codigo": "x"}}
                ],
            }
        )


def test_importa_medios_de_un_inventario_sin_copiar_ficheros_ajenos(tmp_path: Path) -> None:
    origen = tmp_path / "origen"
    origen.mkdir()
    (origen / "cocina.png").write_bytes(b"foto")
    (origen / "nota.txt").touch()
    (origen / ".privado.jpg").touch()
    (tmp_path / "externo.jpg").touch()
    (origen / "fuera.jpg").symlink_to(tmp_path / "externo.jpg")

    destino = tmp_path / "video"
    copiar_recursos(origen, destino)
    assert inventario(destino) == ["recursos/cocina.png"]
    assert (destino / "recursos/cocina.png").read_bytes() == b"foto"


def test_contexto_resuelve_la_carpeta_antes_de_cambiar_de_directorio(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "dani").mkdir()
    ctx = pipeline.contexto(Path("dani"), Config(), Secretos(), False, False)
    assert ctx.ruta(".props.escena.json") == tmp_path / "dani/.props.escena.json"


def test_torre3d_valida_el_paso_actual_y_ocupa_el_fondo() -> None:
    def torre(actual: int) -> Visual:
        return Visual.model_validate(
            {
                "estrategia": "procedural_3d",
                "paleta": "tinta",
                "capas": [{"grafico": {"tipo": "torre3d", "pisos": 8, "actual": actual}}],
            }
        )

    capa = torre(3).capas[0]
    assert capa.posicion == "fondo"
    assert capa.grafico.tipo == "torre3d"
    with pytest.raises(ValidationError, match="actual"):
        torre(9)


def test_pelota_y_personaje3d_validan_sus_parametros() -> None:
    def visual(estrategia: str, grafico: dict[str, object]) -> Visual:
        return Visual.model_validate({"estrategia": estrategia, "capas": [{"grafico": grafico}]})

    assert visual("procedural_2d", {"tipo": "pelota", "senuelos": 3}).capas[0].posicion == "fondo"
    robot = visual("procedural_3d", {"tipo": "personaje3d", "accion": "saluda"})
    assert robot.capas[0].posicion == "fondo"
    with pytest.raises(ValidationError):
        visual("procedural_3d", {"tipo": "personaje3d", "accion": "vuela"})
    with pytest.raises(ValidationError):
        visual("procedural_2d", {"tipo": "pelota", "senuelos": 9})


def test_pegatina_personaje2d_y_escenario3d() -> None:
    def visual(estrategia: str, *graficos: dict[str, object]) -> Visual:
        return Visual.model_validate(
            {"estrategia": estrategia, "capas": [{"grafico": g} for g in graficos]}
        )

    plano = visual(
        "procedural_2d",
        {"tipo": "pegatina", "texto": "VILLAVERDE ALTO", "color": "rojo"},
        {"tipo": "personaje2d", "pose": "movil", "expresion": "sorpresa", "habla": True},
    )
    assert [c.grafico.tipo for c in plano.capas] == ["pegatina", "personaje2d"]
    barrio = visual(
        "procedural_3d", {"tipo": "escenario3d", "escena": "barrio", "accion": "saluda"}
    )
    assert barrio.capas[0].posicion == "fondo"
    with pytest.raises(ValidationError):
        visual("procedural_2d", {"tipo": "personaje2d", "ropa": "azul"})


def test_emoji_y_objetos3d_de_la_biblioteca() -> None:
    def visual(estrategia: str, *graficos: dict[str, object]) -> Visual:
        return Visual.model_validate(
            {"estrategia": estrategia, "capas": [{"grafico": g} for g in graficos]}
        )

    lluvia = visual(
        "procedural_2d",
        {"tipo": "emoji", "emoji": "💸", "animacion": "lluvia"},
        {"tipo": "pegatina", "texto": "1 %", "emoji": "🪫"},
    )
    assert lluvia.capas[0].posicion == "fondo"
    with pytest.raises(ValidationError):
        visual("procedural_2d", {"tipo": "emoji", "emoji": "no es un emoji"})
    escena = visual(
        "procedural_3d",
        {
            "tipo": "objetos3d",
            "objetos": [{"modelo": "maniqui", "accion": "Idle_Talking_Loop"}, {"modelo": "sofa"}],
            "escala": "real",
        },
    )
    assert escena.capas[0].posicion == "fondo"
    with pytest.raises(ValidationError):
        visual("procedural_3d", {"tipo": "objetos3d", "objetos": [{"modelo": "dragon"}]})
    with pytest.raises(ValidationError):
        visual(
            "procedural_3d",
            {"tipo": "objetos3d", "objetos": [{"modelo": "sofa", "accion": "Walk"}]},
        )


def test_codigo_emoji_coincide_con_remotion() -> None:
    from reelgen.biblioteca import codigo_emoji, url_emoji

    assert codigo_emoji("❤️") == "2764"
    assert codigo_emoji("🔥") == "1f525"
    assert url_emoji("❤️").endswith("/assets/Red%20heart/3D/red_heart_3d.png")
