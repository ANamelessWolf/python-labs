"""Tiles, caras y luz: necesita torch pero no la GPU ni los modelos."""
import cv2
import numpy as np
import torch

from photo_enhancer.engine import OVERLAP, Engine, spans
from photo_enhancer.steps import face, finish, light, night, restore


class FakeNet:
    scale = 2

    def __call__(self, tensor):
        return torch.nn.functional.interpolate(tensor, scale_factor=2, mode="nearest")


def test_tiles_rebuild_the_image(scene):
    rgb = scene.astype(np.float32) / 255
    expected = rgb.repeat(2, axis=0).repeat(2, axis=1)
    assert np.allclose(Engine("cpu", tile=128)._tiled(FakeNet(), rgb), expected, atol=1e-5)


def test_spans_cover_everything():
    for length in (1, 128, 129, 200, 500, 1000):
        parts = spans(length, 128)
        assert parts[0][0] == 0 and parts[-1][1] == length
        assert all(start % 8 == 0 and end - start <= 128 for start, end in parts)
        assert all(a[1] - b[0] >= OVERLAP for a, b in zip(parts, parts[1:]))


def test_retries_with_smaller_tile_when_out_of_memory(scene):
    engine = Engine("cpu", tile=512)

    class Net(FakeNet):
        def __call__(self, tensor):
            if tensor.shape[-1] > 128:
                raise torch.cuda.OutOfMemoryError("sin memoria")
            return super().__call__(tensor)

    engine._loaded["x"] = Net()
    assert engine.run("x", scene.astype(np.float32) / 255).shape == (240, 320, 3)
    assert engine.tile == 128


def test_face_selection():
    front = face.TEMPLATE / 5
    assert face.skip_reason(100, front, 64) is None
    assert face.skip_reason(40, front, 64) == "pequeña"
    profile = front.copy()
    profile[2, 0] += 20
    assert face.skip_reason(100, profile, 64) == "de perfil"
    assert face.skip_reason(600, front, 64) == "ya tiene detalle"
    assert face.skip_reason(600, front, 64, force=True) is None


def test_weak_faces_are_protected():
    def make(size, detail):
        return face.Face(size, face.TEMPLATE, None, (100, 100, 100 + size, 100 + size), 1.0, detail)

    assert face.trust(make(40, 20), 100) == 0        # lejana
    assert face.trust(make(200, 3), 100) == 0        # grande pero borrosa
    assert face.trust(make(120, 20), 100) == 1
    assert 0 < face.trust(make(80, 20), 100) < 1
    assert face.trust(make(40, 3), 0) == 1           # proteccion desactivada
    mask = face.guard((400, 600), [make(40, 20)], 100, scale=2)
    assert mask.shape == (400, 600, 1) and mask[240, 240, 0] == 0 and mask[0, 0, 0] == 1
    assert face.guard((400, 600), [make(200, 20)], 100) == 1.0


def test_face_detail_drops_with_blur():
    sharp = np.random.default_rng(0).integers(0, 255, (120, 120, 3), np.uint8)
    blurry = cv2.GaussianBlur(sharp, (0, 0), 4)
    assert face.detail(blurry, (0, 0, 120, 120)) < face.detail(sharp, (0, 0, 120, 120)) / 3


def test_face_blend_keeps_tone_and_texture():
    crop = np.random.default_rng(0).random((512, 512, 3)).astype(np.float32)
    assert not face.blend_delta(crop, crop * 0, 0.0, 0.3).any()
    # Un cambio de tono parejo se descarta entero
    assert np.abs(face.blend_delta(crop, crop + 0.2, 1.0, 0.0)).max() < 1e-4
    smooth = np.full_like(crop, 0.5)
    kept = (crop + face.blend_delta(crop, smooth, 1.0, 0.8)).std()
    lost = (crop + face.blend_delta(crop, smooth, 1.0, 0.0)).std()
    assert kept > lost * 3


def test_night_fixes_tint_haze_and_light():
    # Piel oscura y verdosa sobre fondo negro lavado por un velo verde
    rgb = np.full((300, 400, 3), (0.12, 0.15, 0.10), np.float32)
    rgb[100:200, 150:250] = (0.36, 0.37, 0.27)
    points = face.TEMPLATE / 512 * 100 + [150, 100]
    light, green = night.measure((rgb * 255).astype(np.uint8), [points])
    assert light < 45 and green > 1.2
    out = night.apply(rgb, [points])
    red, green, blue = out[140:160, 190:210].mean((0, 1))
    assert red > green > blue
    light, green = night.measure((out * 255).astype(np.uint8), [points])
    assert abs(light - night.SKIN_LIGHT) < 6 and green < 1.1
    assert out[20:60, 20:60].mean() < rgb[20:60, 20:60].mean()
    # Sin caras tampoco falla
    plain = night.apply(rgb, [])
    assert np.isfinite(plain).all() and 0 <= plain.min() and plain.max() <= 1


def test_denoise_keeps_texture_but_not_color_noise():
    class Smooth:
        def run(self, key, rgb):
            return rgb if key == "jpeg" else np.full_like(rgb, 0.5)

    rgb = np.random.default_rng(0).random((64, 64, 3)).astype(np.float32)
    assert restore.apply(Smooth(), "denoise", rgb, 1.0).std() < 1e-6
    kept = restore.apply(Smooth(), "denoise", rgb, 1.0, 0.4)
    assert kept.std() > 0.03 and np.abs(kept - kept[..., :1]).max() < 1e-5


def test_finish_adds_color_and_repeatable_grain():
    rgb = np.full((300, 400, 3), (0.55, 0.42, 0.35), np.float32)
    rgb[:, ::20] = 0.02
    points = face.TEMPLATE / 512 * 100 + [150, 100]
    plain = finish.apply(rgb, [points], 1.0, 0)
    vivid = finish.apply(rgb, [points], 1.5, 0)
    spread = np.ptp(vivid[..., :], axis=2).mean() - np.ptp(plain, axis=2).mean()
    assert spread > 0.02
    grainy = finish.apply(rgb, [points], 1.0, 1.2)
    assert np.array_equal(grainy, finish.apply(rgb, [points], 1.0, 1.2))
    assert 0.002 < (grainy - plain).std() < 0.03
    assert np.isfinite(finish.apply(rgb, [], 1.4, 1.2)).all()


def test_light_brightens_without_clipping():
    dark = np.random.default_rng(0).random((200, 300, 3)).astype(np.float32) * 0.25
    out = light.apply(dark)
    assert out.mean() > dark.mean() * 1.3 and out.max() <= 1
