"""The AI models use the GPU when allowed and usable, and fall back to the CPU (constitution V)."""

from __future__ import annotations

import numpy as np
import pytest

from laica.imaging import accelerator
from laica.imaging import subject_models as M
from tests.helpers.subject_infos import as_image, disc_photo


def test_choices() -> None:
    assert accelerator.wants_gpu(None) and accelerator.wants_gpu("auto")
    assert not accelerator.wants_gpu("cpu")


def test_no_gpu_switch(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LAICA_NO_GPU", "1")
    assert accelerator.gpu_provider() is None and accelerator.gpu_name() is None


def test_gpu_and_cpu_find_the_same() -> None:
    img = as_image(disc_photo(True)[0])
    cpu = M.analyse(img, gpu=False)
    assert M.device(False) == "cpu"
    gpu = M.analyse(img, gpu=True)
    where = M.device(True)
    assert where == ("gpu" if accelerator.gpu_provider() else "cpu")
    assert gpu.clear == cpu.clear and gpu.name == cpu.name
    assert sorted(o.kind for o in gpu.objects) == sorted(o.kind for o in cpu.objects)
    assert gpu.area == pytest.approx(cpu.area, abs=0.05)


def test_gpu_failure_falls_back_to_the_cpu(monkeypatch: pytest.MonkeyPatch) -> None:
    m = M._get()  # noqa: SLF001

    class Broken:
        def get_inputs(self) -> list[object]:
            raise RuntimeError("GPU lost")

    monkeypatch.setattr(m, "gpu", (Broken(), Broken()))
    monkeypatch.setattr(m, "on_gpu", True)
    out = M.detect(np.zeros((300, 400, 3), dtype=np.uint8))
    assert isinstance(out, list)
    assert not m.on_gpu and m.gpu is None  # this process stays on the CPU from now on
    assert M.saliency(np.zeros((300, 400, 3), dtype=np.uint8)).shape == (M.SALIENCY_SIZE, M.SALIENCY_SIZE)


def test_a_mismatching_gpu_is_not_used(monkeypatch: pytest.MonkeyPatch) -> None:
    m = M._models = M._Models()  # noqa: SLF001 - a fresh process state

    class Wrong:
        def __init__(self, shape: tuple[int, ...]) -> None:
            self.shape = shape

        def get_inputs(self) -> list[object]:
            return [type("I", (), {"name": "x"})()]

        def run(self, _out: object, _feed: object) -> list[np.ndarray]:
            return [np.full(self.shape, 50.0, dtype=np.float32)]

    monkeypatch.setattr(accelerator, "gpu_provider", lambda: "FakeProvider")
    sessions = iter([Wrong((1, 3549, 85)), Wrong((1, 1, 320, 320))])
    monkeypatch.setattr(accelerator, "session", lambda _path, _prov: next(sessions))
    assert M.device(True) == "cpu"
    assert m.gpu is None
    M._models = None  # noqa: SLF001


def test_analysis_process_runs_below_normal_priority() -> None:
    import os

    from laica.imaging.decode_pool import DecodePool, _init_analysis_worker

    pool = DecodePool(processes=1, initializer=_init_analysis_worker)
    try:
        if hasattr(os, "getpriority"):
            assert pool.run(os.getpriority, os.PRIO_PROCESS, 0) >= 10
    finally:
        pool.shutdown()
