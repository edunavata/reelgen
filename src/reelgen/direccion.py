"""Proporciona restricciones visuales al guionista y valida el gasto previsto."""

import json
import shutil
from pathlib import Path

from .artefactos import ficheros
from .config import Config, raiz
from .errores import ConfigError
from .modelos import Guion
from .tecnicas import texto_tecnicas
from .visual import RecursoVisual

EXTENSIONES = {".png", ".jpg", ".jpeg", ".webp", ".mp4", ".webm"}


def copiar_recursos(origen: Path, carpeta: Path) -> None:
    """Prepara el inventario antes de solicitar el guion de un vídeo nuevo."""
    origen = origen.resolve()
    for ruta in ficheros(origen, "**/*"):
        relativa = ruta.relative_to(origen)
        if (
            ruta.suffix.lower() not in EXTENSIONES
            or any(p.startswith(".") for p in relativa.parts)
            or not ruta.resolve().is_relative_to(origen)
        ):
            continue
        destino = carpeta / "recursos" / relativa
        destino.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ruta, destino)


def inventario(carpeta: Path) -> list[str]:
    return [
        str(r.relative_to(carpeta).as_posix())
        for r in ficheros(carpeta, "recursos/**/*")
        if r.suffix.lower() in EXTENSIONES
        and not any(p.startswith(".") for p in r.relative_to(carpeta).parts)
        and r.resolve().is_relative_to(carpeta.resolve())
    ][:30]


def texto_direccion(cfg: Config, carpeta: Path) -> str:
    guia = (raiz() / "prompts" / "visual.md").read_text(encoding="utf-8")
    biblioteca = raiz() / "prompts" / "biblioteca.md"
    if biblioteca.is_file():
        guia += "\n" + biblioteca.read_text(encoding="utf-8")
    if cfg.guion.visual == "local":
        presupuesto = (
            "Modo local. Las estrategias con imagen o vídeo tienen que indicar un medio "
            "del inventario. Usa gráficos procedurales si no hay un recurso adecuado."
        )
    else:
        p = cfg.precios
        presupuesto = (
            f"Modo mixto con presupuesto visual estimado de {cfg.guion.presupuesto_visual_usd:g} USD. "
            f"Imagen o retrato: {p.imagen_usd:g} USD. Vídeo: {p.video_usd_por_s:g} USD por segundo, "
            "además de la imagen inicial. Prioriza recursos locales. Reserva margen para revisión "
            "y para la duración medida de la voz."
        )
        if not cfg.animacion.activa:
            presupuesto += " El vídeo generativo está desactivado; reutiliza un vídeo local."
    return (
        f"{guia}\n{texto_tecnicas()}\n\n{presupuesto}\n"
        f"Inventario: {json.dumps(inventario(carpeta), ensure_ascii=False)}"
    )


def presupuesto_imagenes(g: Guion, cfg: Config) -> float:
    if cfg.imagenes.proveedor == "fake":
        return 0.0
    imagenes = sum(f.requiere_imagen for f in g.frases)
    retrato = bool(g.personaje) and any(f.requiere_imagen and f.personaje for f in g.frases)
    return cfg.precios.imagen_usd * (imagenes * (1.25 if cfg.imagenes.revisar else 1) + retrato)


def errores_direccion(g: Guion, cfg: Config, carpeta: Path) -> list[str]:
    modo = cfg.guion.visual
    if modo == "clasico":
        return []
    disponibles = set(inventario(carpeta))
    errores = []
    for i, frase in enumerate(g.frases, 1):
        visual = frase.visual
        if visual is None:
            errores.append(f"falta el plan visual de la frase {i}")
            continue
        if modo == "local" and frase.requiere_imagen:
            errores.append(f"la frase {i} solicita generación externa en modo local")
        if visual.requiere_video and not cfg.animacion.activa:
            errores.append(f"la frase {i} solicita vídeo generativo y está desactivado")
        for r in (visual.medio, visual.inserto):
            if isinstance(r, RecursoVisual) and r.archivo not in disponibles:
                errores.append(f"recurso de la frase {i} ausente del inventario: {r.archivo}")
    imagenes = presupuesto_imagenes(g, cfg)
    videos = sum(max(2, len(f.texto.split()) / 2.2 + 0.8) for f in g.frases if f.requiere_animacion)
    total = imagenes + (
        cfg.precios.video_usd_por_s * videos if cfg.animacion.proveedor != "fake" else 0
    )
    if modo == "mixto" and total > cfg.guion.presupuesto_visual_usd:
        errores.append(f"el plan visual estima {total:.3f} USD, supera el presupuesto visual")
    return errores


def exigir_direccion(g: Guion, cfg: Config, carpeta: Path) -> None:
    errores = errores_direccion(g, cfg, carpeta)
    if errores:
        raise ConfigError("Plan visual: " + ". ".join(errores))
