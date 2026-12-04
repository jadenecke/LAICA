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
    assert accelerator.gpu_name() is None


def test_gpu_and_cpu_give_the_same_result() -> None:
    img = as_image(disc_photo(True)[0])
    cpu = M.analyse(img, gpu=False)
    assert M.device(False) == "cpu"
    gpu = M.analyse(img, gpu=True)
    assert M.device(True) in ("gpu", "cpu")  # "cpu" on machines without a usable GPU
    assert gpu.clear == cpu.clear and gpu.name == cpu.name
    assert [o.kind for o in gpu.objects] == [o.kind for o in cpu.objects]
    assert gpu.area == pytest.approx(cpu.area, abs=0.01)


def test_gpu_failure_falls_back_to_the_cpu(monkeypatch: pytest.MonkeyPatch) -> None:
    m = M._get()  # noqa: SLF001
    M.device(True)
    calls: list[str] = []

    class Flaky:
        def __init__(self, real: object) -> None:
            self.real = real
            self.failed = False

        def setInput(self, blob: object) -> None:  # noqa: N802
            self.real.setInput(blob)  # type: ignore[attr-defined]

        def forward(self) -> np.ndarray:
            if not self.failed:
                self.failed = True
                calls.append("fail")
                raise RuntimeError("OpenCL error")
            calls.append("ok")
            return self.real.forward()  # type: ignore[attr-defined, no-any-return]

        def setPreferableBackend(self, b: int) -> None:  # noqa: N802
            self.real.setPreferableBackend(b)  # type: ignore[attr-defined]

        def setPreferableTarget(self, t: int) -> None:  # noqa: N802
            self.real.setPreferableTarget(t)  # type: ignore[attr-defined]

    monkeypatch.setattr(m, "on_gpu", True)
    monkeypatch.setattr(m, "detector", Flaky(m.detector))
    out = M.detect(np.zeros((300, 400, 3), dtype=np.uint8))
    assert calls == ["fail", "ok"] and isinstance(out, list)
    assert not m.on_gpu  # this process stays on the CPU from now on
