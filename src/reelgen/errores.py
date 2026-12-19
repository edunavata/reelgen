"""Errores tipados. Todos llevan un mensaje accionable para el usuario."""


class ReelgenError(Exception):
    """Base de los errores esperados: la CLI los muestra sin traza."""


class ConfigError(ReelgenError):
    """Configuracion invalida o clave que falta."""


class ProviderError(ReelgenError):
    """Un proveedor externo (API, CLI, GPU) ha fallado."""


class ValidationError(ReelgenError):
    """Un artefacto generado no cumple el esquema o las reglas."""

    def __init__(self, mensaje: str, errores: list[str] | None = None) -> None:
        super().__init__(mensaje)
        self.errores = errores or []
