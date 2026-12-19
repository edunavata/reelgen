"""Depth Anything V2 small en GPU (extra `gpu`: torch + transformers). Se importa bajo demanda."""

from pathlib import Path
from typing import Any

import cv2
import numpy as np

from ...config import Config
from ...errores import ConfigError, ProviderError

MEDIA, DESV = (0.485, 0.456, 0.406), (0.229, 0.224, 0.225)  # normalizacion de ImageNet
LADO = 518  # lado corto de entrada del modelo (multiplo de 14)


class DepthAnything:
    nombre = "depth_anything"

    def __init__(self, *, cfg: Config, **_: Any) -> None:
        self.cfg = cfg
        self._modelo: Any = None

    def _cargar(self) -> Any:
        if self._modelo is None:
            try:
                import torch
                from transformers import AutoModelForDepthEstimation
            except ImportError as e:
                raise ConfigError(
                    "Falta torch/transformers: instala el extra gpu (`uv sync --extra gpu` o "
                    "`uv tool install -e '.[gpu]'`), o usa [montaje] movimiento = \"plano\""
                ) from e
            disp = "cuda" if torch.cuda.is_available() else "cpu"
            modelo = AutoModelForDepthEstimation.from_pretrained(self.cfg.profundidad.modelo)
            self._modelo = (modelo.to(disp).eval(), torch, disp)
        return self._modelo

    def estimar(self, imagen: Path) -> np.ndarray:
        modelo, torch, disp = self._cargar()
        bgr = cv2.imread(str(imagen), cv2.IMREAD_COLOR)
        if bgr is None:
            raise ProviderError(f"No se puede leer {imagen.name}")
        h, w = bgr.shape[:2]
        s = LADO / min(h, w)
        tam = (max(14, round(w * s / 14) * 14), max(14, round(h * s / 14) * 14))
        rgb = cv2.cvtColor(cv2.resize(bgr, tam, interpolation=cv2.INTER_CUBIC), cv2.COLOR_BGR2RGB)
        x = (rgb.astype(np.float32) / 255 - MEDIA) / DESV
        t = torch.from_numpy(x.transpose(2, 0, 1)[None].astype(np.float32)).to(disp)
        with torch.no_grad():
            d = modelo(pixel_values=t).predicted_depth[0].float().cpu().numpy()
        return cv2.resize(d, (w, h), interpolation=cv2.INTER_LINEAR)  # type: ignore[no-any-return]
