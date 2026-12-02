"""The runner's model engine: the native counterpart of src/engine/worker.js, same messages.

In:  {type: 'load', id, card, blob? (a model imported into the page: fp32 ONNX bytes), ...} | {type: 'run', job, ...}
     | {type: 'cancel', job}
Out: {type: 'loading', phase} | {type: 'loaded', id, backend, precision, gpu, adapter, seconds, bench_call_seconds}
     | {type: 'start', job, base, offset, windows, steps} | {type: 'step', job, step, steps, elapsed}
     | {type: 'done', job, heights, seconds} | {type: 'cancelled', job} | {type: 'error', job?, request, message}

One message at a time, except cancellation; the latest run wins (as worker.js and the desktop worker). Built-in models
come from the runner's packages (Store); a model imported in the page arrives as its fp32 bytes. Every run builds its
own denoiser (its GPU inputs belong to that run only: run isolation).
"""
import threading
import time

import numpy as np

from model import Model
from sampler import MARGIN, TILE_CELLS, sample_morph


class Engine:
    def __init__(self, store, send):
        self.store, self.send = store, send       # send(message dict), thread-safe
        self.model, self.latest = None, 0
        self.lock = threading.Lock()              # one load or run at a time

    # Called on the socket's thread for every message; runs and loads go to a worker thread in order.
    def handle(self, message):
        kind = message.get("type")
        if kind == "cancel":
            if message.get("job") == self.latest:
                self.latest = -1
            return
        if kind == "run":
            self.latest = message["job"]
        threading.Thread(target=self._serial, args=(message,), daemon=True).start()

    def _serial(self, message):
        with self.lock:
            try:
                if message["type"] == "load":
                    self._load(message)
                elif message["type"] == "run":
                    if message["job"] != self.latest:
                        self.send({"type": "cancelled", "job": message["job"]})
                    elif self.model is None:
                        raise RuntimeError("Load a model first")
                    else:
                        self._run(message)
            except Exception as error:
                self.send({"type": "error", "job": message.get("job"),
                           "request": "load" if message["type"] == "load" else "sample", "message": str(error)})

    def _load(self, message):
        started = time.perf_counter()
        self.model = None
        self.send({"type": "loading", "phase": "compile"})
        blob = message.get("blob")
        if blob is not None:            # imported in the page: fp32 graph only
            model = Model(message["card"], bytes(blob), None)
        else:
            header, fp32, fp16 = self.store.read(message["id"])
            model = Model(header["card"], fp32, fp16)
        self.model = model
        self.send({"type": "loaded", "id": message["id"],
                   "backend": "directml" if model.provider == "DmlExecutionProvider" else "cpu",
                   "precision": model.precision, "gpu": model.device_name,
                   # For the study: the maker only; no family is known natively, no model name is sent.
                   "adapter": {"vendor": model.device_vendor, "architecture": None, "fallback": False}
                   if model.device_vendor else None,
                   "bench_call_seconds": None, "seconds": time.perf_counter() - started})

    def _run(self, m):
        job, model, started = m["job"], self.model, time.perf_counter()
        n, tiles = int(m["n"]), [int(t) for t in m["tiles"]]
        side, windows = n // TILE_CELLS, []
        for ty in range(side):
            for tx in range(side):
                if tiles[ty * side + tx]:
                    windows.append([(ty * TILE_CELLS - MARGIN) * 2, (tx * TILE_CELLS - MARGIN) * 2, 1024])
        reshape = lambda a, c=None: None if a is None else np.asarray(a, np.float32).reshape((c, n // 16, n // 16) if c else (n, n))
        planes = m.get("planes")
        planes = None if planes is None or not model.has_map else np.asarray(planes, np.float32).reshape(4, n // 16, n // 16)
        result = sample_morph(
            model.denoiser(m.get("strength"), float(m["blur"])), model.card, reshape(m["sculpt"]), tiles,
            int(m["seed"]), int(m["steps"]), float(m.get("churn") or 0.0), float(m["blur"]), planes=planes,
            layers=reshape(m.get("layers")), push=m.get("push"), level=float(m.get("level") or 192.0),
            keep_detail=float(m.get("keep", 1.0)), noise=None if m.get("noise") is None else m["noise"],
            is_cancelled=lambda: job != self.latest,
            on_start=lambda base, offset, steps: self.send({"type": "start", "job": job, "base": base, "offset": offset,
                                                            "windows": windows, "steps": steps}),
            on_step=lambda index, total: self.send({"type": "step", "job": job, "step": index + 1, "steps": total,
                                                    "elapsed": time.perf_counter() - started}))
        if result is None:
            self.send({"type": "cancelled", "job": job})
            return
        self.send({"type": "done", "job": job, "heights": result[0], "seconds": time.perf_counter() - started})
