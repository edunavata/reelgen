"""Storyboard, coherencia visual (ficha y referencias), camara del storyboard, profundidad de
campo y palabras fantasma de Whisper."""

import base64
import json
import logging
import subprocess
from pathlib import Path

import httpx
import numpy as np
import pytest

from reelgen import piezas, pipeline
from reelgen.config import Config, GuionCfg, ParallaxCfg, Secretos
from reelgen.costes import Coste
from reelgen.ffmpeg import silencio_final
from reelgen.http import Http
from reelgen.modelos import (
    Edicion,
    EscenaEdicion,
    Guion,
    Palabra,
    Storyboard,
    errores_de_guion,
    errores_de_storyboard,
)
from reelgen.pasos.base import Contexto
from reelgen.pasos.edicion import aplicar_storyboard
from reelgen.pasos.guion import PasoGuion, escribir_guion
from reelgen.pasos.imagenes import PasoImagenes, PasoPersonaje
from reelgen.pasos.storyboard import PasoStoryboard
from reelgen.pasos.subtitulos import corregir_con_guion, descartar_en_silencio
from reelgen.providers.base import Completado, Imagen
from reelgen.providers.images.openrouter import OpenRouterImages
from reelgen.providers.llm.fake import FakeLLM, storyboard
from reelgen.render import retocar

LOG = logging.getLogger("t")


def sb(**cambios: object) -> Storyboard:
    return Storyboard.model_validate(storyboard() | cambios)


def ctx_en(tmp_path: Path) -> Contexto:
    (tmp_path / "idea.txt").write_text("los pulpos")
    return Contexto(cfg=Config(), secretos=Secretos(), carpeta=tmp_path, log=LOG)


# --- storyboard ---------------------------------------------------------------------------


def test_reglas_del_storyboard() -> None:
    assert errores_de_storyboard(sb(), GuionCfg()) == []
    d = storyboard()
    d["escenas"][0] |= {"escenario": "luna"}
    d["escenas"][2] |= {"parallax": True}  # plano detalle
    d["escenas"][7] |= {"parallax": True}  # estatico
    e = " | ".join(errores_de_storyboard(Storyboard.model_validate(d), GuionCfg()))
    assert "escenario 'luna'" in e and "escena 3 es un plano detalle" in e
    assert "escena 8 es estatica" in e
    sin = sb(personaje=None)
    assert any("no hay ficha" in x for x in errores_de_storyboard(sin, GuionCfg()))
    assert "escenas, debe haber entre 11" in " ".join(
        errores_de_storyboard(sb(), GuionCfg(escenas_min=11, escenas_max=12))
    )


def test_el_guion_debe_tener_una_escena_por_plan() -> None:
    g = Guion.model_validate_json(FakeLLM().completar("s", "idea").texto)
    assert errores_de_guion(g, GuionCfg(), sb=sb()) == []
    once = sb(escenas=storyboard()["escenas"] + storyboard()["escenas"][:1])
    assert any("el storyboard tiene 11" in x for x in errores_de_guion(g, GuionCfg(), None, once))


def test_storyboard_con_premisa_y_el_guion_se_escribe_desde_el(tmp_path: Path) -> None:
    ctx = ctx_en(tmp_path)
    llm = Registro()
    ctx._proveedores[("llm", "claude")] = llm
    PasoStoryboard().run(ctx)
    guardado = json.loads((tmp_path / "storyboard.json").read_text())
    assert guardado["premisa"] == "angulo 1 de la idea" and len(guardado["escenas"]) == 10
    assert (tmp_path / "premisas.json").exists()
    llm.pedidos.clear()
    PasoGuion().run(ctx)
    tareas = [json.loads(u)["tarea"] if u.startswith("{") else "guion" for u in llm.pedidos]
    # sin premisas (ya estan); el pulido falso no cambia nada: no se vuelve a puntuar
    assert tareas == ["guion", "guion", "guion", "critica", "pulido"]
    pedidos = [u for u in llm.pedidos if not u.startswith("{")]
    assert all("Storyboard del reel" in u and '"camara":"push_in"' in u for u in pedidos)
    critica = json.loads(llm.pedidos[3])
    assert critica["storyboard"]["personaje"]["nombre"] == "Pulpo"
    assert json.loads((tmp_path / "guion.json").read_text())["estilo"] == guardado["estilo"]


class Registro(FakeLLM):
    def __init__(self, **por_tarea: str) -> None:
        self.pedidos: list[str] = []
        self.por_tarea = por_tarea

    def completar(self, sistema: str, usuario: str) -> Completado:
        self.pedidos.append(usuario)
        if usuario.startswith("{") and (t := json.loads(usuario)["tarea"]) in self.por_tarea:
            return Completado(texto=self.por_tarea[t])
        return super().completar(sistema, usuario)


def test_el_pulido_no_puede_bajar_la_coherencia(caplog: pytest.LogCaptureFixture) -> None:
    original = json.loads(FakeLLM().completar("s", "idea").texto)
    pulido = json.loads(json.dumps(original))
    pulido["escenas"][-1]["texto"] = "Asi que si: tres corazones."
    notas = [
        {"candidato": 1, "gancho": 5, "sorpresa": 5, "ritmo": 5, "remate": 5, "coherencia": 8},
        {"candidato": 2, "gancho": 9, "sorpresa": 9, "ritmo": 9, "remate": 9, "coherencia": 6},
    ]
    llm = Registro(pulido=json.dumps(pulido), critica=json.dumps({"puntuaciones": notas}))
    cfg = GuionCfg(premisas=0, candidatos=1)
    with caplog.at_level(logging.WARNING):
        g, _ = escribir_guion(llm, "s", "idea", cfg, LOG, None)  # type: ignore[arg-type]
    assert g.escenas[-1].texto == original["escenas"][-1]["texto"]
    assert "baja la coherencia" in caplog.text
    notas[1]["coherencia"] = 8  # igual: vale el pulido
    llm = Registro(pulido=json.dumps(pulido), critica=json.dumps({"puntuaciones": notas}))
    g, _ = escribir_guion(llm, "s", "idea", cfg, LOG, None)  # type: ignore[arg-type]
    assert g.escenas[-1].texto == "Asi que si: tres corazones."


def test_video_de_antes_del_storyboard_no_se_rehace(tmp_path: Path) -> None:
    ctx = ctx_en(tmp_path)
    (tmp_path / "guion.json").write_text(FakeLLM().completar("s", "idea").texto)
    sin = PasoGuion().huella_entradas(ctx)
    from reelgen.modelos import PasoMeta

    ctx.meta.pasos["guion"] = PasoMeta(huella="h", version=4)
    assert PasoStoryboard().salida_valida(ctx)
    PasoStoryboard().run(ctx)
    assert not (tmp_path / "storyboard.json").exists()
    assert PasoGuion().huella_entradas(ctx) == sin and "storyboard.json" not in sin
    assert PasoPersonaje().salida_valida(ctx)
    piezas.marcar_para_rehacer(tmp_path, ctx.meta, "storyboard")  # si lo pides, se genera
    assert not PasoStoryboard().salida_valida(ctx) and "guion" not in ctx.meta.pasos


def test_piezas_storyboard_y_personaje(tmp_path: Path) -> None:
    assert piezas.parsear("Storyboard") == "storyboard" and piezas.parsear("personaje")
    with pytest.raises(Exception, match="editalo en storyboard.json"):
        piezas.guardar_manual(tmp_path, ctx_en(tmp_path).meta, "storyboard", tmp_path / "x")


# --- imagenes: ficha identica y referencias ----------------------------------------------------


class Captura:
    nombre = "captura"

    def __init__(self) -> None:
        self.pedidos: dict[str, tuple[str, list[str]]] = {}

    def generar(self, prompt: str, destino: Path, referencias: object = ()) -> Imagen:
        ruta = destino.with_suffix(".png")
        ruta.write_bytes(destino.name.encode())
        self.pedidos[destino.name] = (prompt, [Path(str(r)).name for r in referencias])  # type: ignore[attr-defined]
        return Imagen(ruta=ruta, coste=Coste())


def test_ficha_identica_y_referencias_de_personaje_y_escenario(tmp_path: Path) -> None:
    ctx = ctx_en(tmp_path)
    (tmp_path / "storyboard.json").write_text(json.dumps(storyboard()))
    (tmp_path / "guion.json").write_text(FakeLLM().completar("s", "idea").texto)
    prov = Captura()
    ctx._proveedores[("images", "openrouter")] = prov
    PasoPersonaje().run(ctx)
    PasoImagenes().run(ctx)
    retrato, refs = prov.pedidos["personaje"]
    assert "reddish-brown mottled skin" in retrato and refs == []
    ficha = "Main character, Pulpo (identity): a common octopus with reddish-brown mottled skin"
    p = {k: v for k, v in prov.pedidos.items() if k.startswith("img_")}
    assert all(ficha in p[f"img_{i:02d}"][0] for i in (1, 2, 3, 6, 7))
    assert "img_05" not in p  # escena animada: sin imagen
    assert "Mood: asombro, conveyed through the character's facial expression" in p["img_01"][0]
    assert "Mood: misterio, conveyed through the lighting" in p["img_04"][0]  # sin personaje
    assert all("Absolutely no text" in v[0] for v in prov.pedidos.values())
    assert "clothes, pose and expression as described for this scene" in p["img_02"][0]
    assert ficha not in p["img_04"][0]  # la escena 4 no tiene personaje
    assert p["img_01"][1] == ["personaje.png"]  # primera vez en el arrecife: solo el retrato
    assert p["img_02"][1] == ["personaje.png", "img_01.png"]  # el arrecife se repite
    assert p["img_04"][1] == []  # primera vez en mar abierto, sin personaje
    assert p["img_06"][1] == ["personaje.png", "img_04.png"]
    assert "rocky coral reef" in p["img_02"][0] and "Reference images" in p["img_02"][0]
    assert "foreground, a middle ground and a distant background" in p["img_02"][0]
    assert "middle ground" not in p["img_01"][0]  # sin parallax
    # cambiar la referencia rehace las escenas que la usan, no las demas
    (tmp_path / "img_04.png").write_bytes(b"otra")
    g = ctx.guion()
    pendientes = [i for i in range(1, 11) if PasoImagenes().estado_escena(ctx, g, i)[0]]
    assert pendientes == [6, 9]


def test_openrouter_manda_las_referencias_como_image_url(tmp_path: Path) -> None:
    vistas: list[httpx.Request] = []
    png = b"\x89PNG"
    url = f"data:image/png;base64,{base64.b64encode(png).decode()}"

    def m(req: httpx.Request) -> httpx.Response:
        vistas.append(req)
        return httpx.Response(
            200, json={"choices": [{"message": {"images": [{"image_url": {"url": url}}]}}]}
        )

    http = Http(transport=httpx.MockTransport(m), reintentos=0)
    prov = OpenRouterImages(cfg=Config(), secretos=Secretos(openrouter_api_key="k"), http=http)
    (tmp_path / "personaje.jpg").write_bytes(b"cara")
    prov.generar("un pulpo", tmp_path / "img_01", [tmp_path / "personaje.jpg"])
    contenido = json.loads(vistas[0].content)["messages"][0]["content"]
    assert contenido[0] == {"type": "text", "text": "Generate an image: un pulpo"}
    assert contenido[1] == {
        "type": "image_url",
        "image_url": {"url": f"data:image/jpeg;base64,{base64.b64encode(b'cara').decode()}"},
    }


# --- camara, profundidad de campo y vineta --------------------------------------------------------


def test_la_camara_sale_del_storyboard() -> None:
    ed = Edicion(escenas=[EscenaEdicion(escena=i, movimiento="fijo", intensidad="media")
                          for i in range(1, 11)])  # fmt: skip
    movs = [e.movimiento for e in aplicar_storyboard(ed, sb()).escenas]
    assert movs == ["zoom_in", "pan_der", "fijo", "zoom_out", "zoom_in",
                    "pan_izq", "zoom_in", "fijo", "zoom_out", "zoom_in"]  # fmt: skip
    assert all(e.intensidad == "media" for e in aplicar_storyboard(ed, sb()).escenas)
    assert aplicar_storyboard(ed, None) == ed


def test_profundidad_de_campo_y_vineta() -> None:
    rng = np.random.default_rng(0)
    img = rng.integers(0, 255, (200, 120, 3), dtype=np.uint8)
    mapa = np.full((200, 120), -1.0, np.float32)
    mapa[:100] = 1.0  # arriba, primer plano; abajo, fondo
    solo_foco = retocar(img, mapa, ParallaxCfg(vineta=0, desenfoque=0.05))
    assert np.array_equal(solo_foco[:90], img[:90])  # el primer plano, nitido
    assert solo_foco[110:].std() < img[110:].std() * 0.6  # el fondo, desenfocado
    gris = np.full((200, 120, 3), 200, np.uint8)
    v = retocar(gris, np.zeros((200, 120), np.float32), ParallaxCfg(desenfoque=0, vineta=0.3))
    assert v[100, 60, 0] >= 199 and v[0, 0, 0] < 150  # esquinas mas oscuras
    nada = retocar(img, mapa, ParallaxCfg(desenfoque=0, vineta=0))
    assert np.array_equal(nada, img)


# --- palabras fantasma de Whisper ---------------------------------------------------------------


def pals(*ws: tuple[str, float]) -> list[Palabra]:
    return [Palabra(w=w, ini=t, fin=t + 0.3) for w, t in ws]


def test_descarta_las_palabras_del_silencio_final() -> None:
    w = pals(("hola", 0.0), ("mundo", 0.4), ("gracias", 2.0), ("por", 2.3))
    assert [p.w for p in descartar_en_silencio(w, 1.0)] == ["hola", "mundo"]
    assert descartar_en_silencio(w, None) == w
    assert descartar_en_silencio(w, 0.0) == w  # todo en silencio: el detector se equivoca


def test_las_palabras_que_no_casan_no_estiran_el_tiempo() -> None:
    w = pals(("el", 0.0), ("pulpo", 0.3), ("nade", 0.6), ("suscribete", 3.0), ("ya", 3.4))
    out = corregir_con_guion(w, "El pulpo nada.")
    assert [p.w for p in out] == ["El", "pulpo", "nada."]
    assert out[-1].fin < 1.0  # no se alarga hasta las palabras fantasma


def test_detecta_el_silencio_final(tmp_path: Path) -> None:
    audio = tmp_path / "a.mp3"
    subprocess.run(
        ["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i",
         "sine=frequency=300:duration=1", "-af", "apad=pad_dur=1.5", str(audio)],
        check=True, stdin=subprocess.DEVNULL,
    )  # fmt: skip
    t = silencio_final(audio)
    assert t is not None and 0.9 < t < 1.2
    tono = tmp_path / "b.mp3"
    subprocess.run(
        ["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i",
         "sine=frequency=300:duration=1", str(tono)],
        check=True, stdin=subprocess.DEVNULL,
    )  # fmt: skip
    assert silencio_final(tono) is None


def test_dry_run_con_storyboard_y_personaje(tmp_path: Path) -> None:
    cli = {
        s: {"proveedor": "fake"}
        for s in ("guion", "voz", "subtitulos", "edicion", "imagenes", "profundidad")
    }
    cli["montaje"] = {"ancho": 270, "alto": 480, "musica": False, "sfx": False}
    carpeta = pipeline.nueva_carpeta("los pulpos", cli, base=tmp_path)
    from reelgen.config import cargar

    ctx = pipeline.contexto(carpeta, cargar(cli=cli, carpeta_video=carpeta).cfg, Secretos(),
                            interactivo=False, verboso=False)  # fmt: skip
    pipeline.ejecutar(ctx)
    assert (carpeta / "storyboard.json").exists() and (carpeta / "personaje.png").exists()
    ed = json.loads((carpeta / "edicion.json").read_text())
    assert [e["movimiento"] for e in ed["escenas"]][:4] == [
        "zoom_in",
        "pan_der",
        "fijo",
        "zoom_out",
    ]
    plan = pipeline.calcular_plan(ctx)
    assert {p.pieza for p in plan.piezas} >= {"storyboard", "personaje"} and not plan.pendientes()
