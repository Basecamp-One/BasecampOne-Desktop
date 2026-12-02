"""A model in ONNX Runtime for the runner (the native counterpart of src/engine/worker.js load/run).

Tries DirectML (any DirectX 12 GPU on Windows) first, then the CPU. The graph is the model package's; packages for
the runner carry an fp16-safe half-precision graph (tools: runner/fp16_safe.py) next to the fp32 one, and the runner
uses it on the GPU. Checks the graph's inputs against the ones this engine feeds, as worker.js does.
"""
import sys
import time

import numpy as np
import onnxruntime as ort

KNOWN_INPUTS = {"x", "sigma", "guide", "detail", "known", "coarseness", "map"}
f32 = np.float32


VENDORS = {0x10DE: "nvidia", 0x1002: "amd", 0x1022: "amd", 0x8086: "intel", 0x5143: "qualcomm", 0x1414: "microsoft"}


def high_performance_adapter():
    """(name, maker) of the adapter DXGI ranks first for high performance: the one DirectML's performance_preference
    'high_performance' picks. The maker is coarse ('nvidia', 'amd', 'intel', ...), as the study records it (
    maker and family, never a model name). (None, None) if it cannot be asked (not Windows, old DXGI)."""
    try:
        import ctypes
        from ctypes import wintypes

        class GUID(ctypes.Structure):
            _fields_ = [("a", ctypes.c_uint32), ("b", ctypes.c_uint16), ("c", ctypes.c_uint16), ("d", ctypes.c_ubyte * 8)]

        def guid(text):
            p = text.split("-")
            tail = bytes.fromhex(p[3] + p[4])
            return GUID(int(p[0], 16), int(p[1], 16), int(p[2], 16), (ctypes.c_ubyte * 8)(*tail))

        class DESC1(ctypes.Structure):
            _fields_ = [("Description", ctypes.c_wchar * 128), ("VendorId", ctypes.c_uint), ("DeviceId", ctypes.c_uint),
                        ("SubSysId", ctypes.c_uint), ("Revision", ctypes.c_uint), ("DedicatedVideoMemory", ctypes.c_size_t),
                        ("DedicatedSystemMemory", ctypes.c_size_t), ("SharedSystemMemory", ctypes.c_size_t),
                        ("Luid", ctypes.c_int64), ("Flags", ctypes.c_uint)]

        dxgi = ctypes.WinDLL("dxgi")
        factory = ctypes.c_void_p()
        if dxgi.CreateDXGIFactory1(ctypes.byref(guid("c1b6694f-ff09-44a9-b03c-77900a0a1d17")), ctypes.byref(factory)):
            return None, None                                      # no IDXGIFactory6
        method = lambda obj, index, *types: ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *types)(
            ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0][index])
        adapter = ctypes.c_void_p()
        enum = method(factory, 29, ctypes.c_uint, ctypes.c_int, ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p))
        hr = enum(factory, 0, 2, ctypes.byref(guid("29038f61-3839-4626-91fd-086879011a05")), ctypes.byref(adapter))
        name = vendor = None
        if hr == 0 and adapter:
            desc = DESC1()
            if method(adapter, 10, ctypes.POINTER(DESC1))(adapter, ctypes.byref(desc)) == 0:
                name = desc.Description.strip() or None
                vendor = VENDORS.get(desc.VendorId, "other")
            method(adapter, 2)(adapter)                            # Release
        method(factory, 2)(factory)
        return name, vendor
    except Exception:
        return None, None


class Model:
    # DirectML on the high-performance adapter: on a laptop the dedicated GPU, not the integrated one the browser picks
    # (on a test machine high_performance chose the discrete RTX card, minimum_power the integrated Ryzen GPU).
    DML_OPTIONS = {"performance_preference": "high_performance", "device_filter": "gpu"}

    def __init__(self, card, graph_fp32, graph_fp16=None, providers=("DmlExecutionProvider", "CPUExecutionProvider")):
        self.card = card
        available = set(ort.get_available_providers())
        attempts = []
        for provider in providers:
            if provider in available:
                if provider != "CPUExecutionProvider" and graph_fp16:
                    attempts.append((provider, "fp16", graph_fp16))
                attempts.append((provider, "fp32", graph_fp32))
        last = f"Requested providers unavailable (installed: {sorted(available)})"
        for provider, precision, graph in attempts:
            try:
                options = ort.SessionOptions()
                options.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
                if provider == "DmlExecutionProvider":      # required by the DirectML provider
                    options.enable_mem_pattern = False
                    options.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
                started = time.perf_counter()
                options_for = self.DML_OPTIONS if provider == "DmlExecutionProvider" else {}
                session = ort.InferenceSession(graph, options, providers=[(provider, options_for)])
                if provider not in session.get_providers():
                    raise RuntimeError(f"Session opened without {provider}")
                unknown = {i.name for i in session.get_inputs()} - KNOWN_INPUTS
                if unknown:
                    raise ValueError(f"This model needs a newer version of Basecamp One (unknown inputs: "
                                     f"{', '.join(sorted(unknown))})")
                self.session, self.provider, self.precision = session, provider, precision
                name, vendor = high_performance_adapter() if provider == "DmlExecutionProvider" else ("CPU", None)
                self.device_name, self.device_vendor = name or "GPU", vendor
                self.has_map = "map" in {i.name for i in session.get_inputs()}
                self._warmup()
                self.load_seconds = time.perf_counter() - started
                return
            except ValueError:
                raise
            except Exception as error:
                last = f"{provider} {precision}: {error}"
                print(f"Model load failed on {last}", file=sys.stderr, flush=True)
                self.session = None
                session = None
        raise RuntimeError(f"No backend could run the model: {last}")

    def _warmup(self):
        n = self.card["tile"]
        w = n * self.card.get("pack", 1)
        self.denoiser(None, 192.0)(np.zeros((w, w), f32), 1.0, np.zeros((n, n), f32), None)

    def denoiser(self, strength, blur):
        """denoise(x, sigma, guide, map) for sampler.sample_morph, with the run's detail and coarseness bound
        (worker.js run: detail = 2 strength - 1 when fixed, known = 0 for auto; coarseness = log2(blur / 96))."""
        n = self.card["tile"]
        w = n * self.card.get("pack", 1)
        fixed = {"detail": np.array([0.0 if strength is None else 2 * min(1.0, max(0.0, strength)) - 1], f32),
                 "known": np.array([0.0 if strength is None else 1.0], f32),
                 "coarseness": np.array([np.log2(blur / 96.0)], f32)}
        empty = np.zeros((1, 6, n, n), f32) if self.has_map else None

        # ORT transfers these arrays to the adapter owned by this session. Separately allocated
        # DML buffers can cause device loss on hybrid laptops during the very first inference.
        def denoise(x, sigma, guide, mp):
            feed = dict(fixed, x=x.reshape(1, 1, w, w), sigma=np.array([sigma], f32),
                        guide=guide.reshape(1, 1, n, n))
            if self.has_map:
                feed["map"] = empty if mp is None else mp.reshape(1, 6, n, n)
            return self.session.run(None, feed)[0].reshape(w, w)
        return denoise
