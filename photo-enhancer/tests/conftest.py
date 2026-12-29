import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


@pytest.fixture
def scene():
    """Foto sintetica con degradado, textura y color."""
    y, x = np.mgrid[0:120, 0:160].astype(np.float32)
    texture = np.random.default_rng(1).normal(0, 4, (120, 160))
    return np.clip(np.dstack([x + texture + 40, y + texture + 60, 200 - x / 2 + texture]), 0, 255).astype(np.uint8)
