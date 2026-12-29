"""Carga perezosa de modelos (una vez por corrida) e inferencia por tiles. Aqui se importa torch."""
from __future__ import annotations

import warnings

import numpy as np
import spandrel
import spandrel_extra_arches
import torch

from .errors import ConfigError
from .models import MODELS_DIR, model_path

spandrel_extra_arches.install(ignore_duplicates=True)

warnings.filterwarnings("ignore", module="torchvision")  # avisos de facexlib, no accionables

OVERLAP = 64
MIN_TILE = 128


def spans(length: int, tile: int) -> list[tuple[int, int]]:
    """Tramos de hasta tile que cubren length con solape OVERLAP.

    Empiezan en multiplos de 8: Real-ESRGAN x2 agrupa pixeles de 2 en 2 y FBCNN sigue la rejilla del JPG, asi que un
    tile desfasado no coincide con su vecino.
    """
    tile -= tile % 8
    if length <= tile:
        return [(0, length)]
    return [(s, min(s + tile, length)) for s in range(0, length - OVERLAP, tile - OVERLAP)]


def ramp(start: int, end: int, length: int, scale: int) -> np.ndarray:
    """Peso que sube y baja en los bordes interiores del tile, para fundirlo con el vecino sin costura."""
    size, edge = (end - start) * scale, OVERLAP * scale
    weight = np.ones(size, np.float32)
    slope = (np.arange(edge, dtype=np.float32) + 0.5) / edge
    if start > 0:
        weight[:edge] = slope
    if end < length:
        weight[-edge:] = np.minimum(weight[-edge:], slope[::-1])
    return weight


class Engine:
    def __init__(self, device: str = "cuda", tile: int = 512):
        if device == "cuda" and not torch.cuda.is_available():
            raise ConfigError("CUDA no está disponible. Revisa el driver o usa --device cpu.")
        self.device = torch.device(device)
        self.tile = tile
        self._loaded: dict = {}

    def model(self, key: str):
        if key not in self._loaded:
            if key == "detect":
                from facexlib.detection import init_detection_model
                net = init_detection_model("retinaface_resnet50", device=self.device, model_rootpath=str(MODELS_DIR))
            elif key == "parse":
                from facexlib.parsing import init_parsing_model
                net = init_parsing_model("parsenet", device=self.device, model_rootpath=str(MODELS_DIR))
            else:
                net = spandrel.ModelLoader(device=self.device).load_from_file(model_path(key)).eval()
            self._loaded[key] = net
        return self._loaded[key]

    def tensor(self, rgb: np.ndarray) -> torch.Tensor:
        return torch.from_numpy(np.ascontiguousarray(rgb.transpose(2, 0, 1)))[None].to(self.device)

    @staticmethod
    def array(tensor: torch.Tensor) -> np.ndarray:
        return tensor[0].float().cpu().numpy().transpose(1, 2, 0)

    def run(self, key: str, rgb: np.ndarray) -> np.ndarray:
        """Aplica un modelo de imagen; si falta VRAM reintenta con tiles de la mitad."""
        net = self.model(key)
        while True:
            try:
                return self._tiled(net, rgb)
            except torch.cuda.OutOfMemoryError:
                if self.tile // 2 < MIN_TILE:
                    raise
                self.tile //= 2
            torch.cuda.empty_cache()

    @torch.inference_mode()
    def _tiled(self, net, rgb: np.ndarray) -> np.ndarray:
        height, width = rgb.shape[:2]
        scale = net.scale
        out = np.zeros((height * scale, width * scale, 3), np.float32)
        total = np.zeros((height * scale, width * scale, 1), np.float32)
        for y0, y1 in spans(height, self.tile):
            for x0, x1 in spans(width, self.tile):
                result = self.array(net(self.tensor(rgb[y0:y1, x0:x1])))
                weight = np.outer(ramp(y0, y1, height, scale), ramp(x0, x1, width, scale))[..., None]
                area = slice(y0 * scale, y1 * scale), slice(x0 * scale, x1 * scale)
                out[area] += result * weight
                total[area] += weight
        return out / total
