"""Diffusion sampling over a terrain of 768 m tiles: a numpy port of src/engine/sampler.js (itself a port of the
desktop worker's morph_sample). Same windows, blending, schedule, Heun/churn steps, Realify and suggestion-layer
handling; see sampler.js for the reasoning behind each part.

Differences from the JS, on purpose:
- Random numbers: numpy's PCG64 seeded with the run's seed (the JS uses xoshiro128** + Box-Muller). A seed gives the
  same terrain every time in this runner, not the same terrain as the browser engine.
- Vectorised (whole arrays instead of loops); float32 state as the JS's Float32Arrays, spectral work in float64.
"""
import math

import numpy as np

from spectral import radial_filter, split_gain, upsample_exact

WINDOW = 512
TILE_CELLS = 384
MARGIN = (WINDOW - TILE_CELLS) // 2
OVERLAP = 2 * MARGIN
S_TMIN, S_TMAX, S_NOISE = 0.05, 50.0, 1.003
f32 = np.float32


class _Prefetch:
    """Calls `draw` on one background thread, one result ahead; take() returns results in call order."""

    def __init__(self, draw):
        from concurrent.futures import ThreadPoolExecutor
        self._draw, self._pool = draw, ThreadPoolExecutor(1)
        self._next = self._pool.submit(draw)

    def take(self):
        result = self._next.result()
        self._next = self._pool.submit(self._draw)
        return result

    def close(self):
        self._pool.shutdown(wait=True)


def schedule(low, high, rho, steps):
    """EDM schedule from high to low (rho), then 0; float64, rounded to float32 (sampler.js schedule)."""
    a, b = high ** (1 / rho), low ** (1 / rho)
    i = np.arange(steps) / (steps - 1) if steps > 1 else np.zeros(1)
    return np.append((a + i * (b - a)) ** rho, 0.0).astype(f32)


def ramp(size=WINDOW, overlap=OVERLAP):
    i = np.arange(size)
    return np.maximum(1e-3, np.minimum(1.0, np.minimum(i + 0.5, size - i - 0.5) / overlap)).astype(f32)


def reflect_pad(grid, pad):
    """Mirror padding without repeating the edge cell (numpy 'reflect' mode); works on (..., n, n)."""
    widths = [(0, 0)] * (grid.ndim - 2) + [(pad, pad), (pad, pad)]
    return np.pad(grid, widths, mode="reflect")


def block_mean2(grid):
    n = grid.shape[-1] // 2
    return grid.reshape(n, 2, n, 2).mean((1, 3), dtype=np.float64).astype(f32)


def split(field, spacing, cutoff, taper):
    return radial_filter(field, spacing, split_gain(cutoff, taper))


def upsample2(grid, offset=0.0):
    """2x bilinear (align_corners False) of an n x n grid plus an offset: the 1 m display grid (sampler.js upsample2)."""
    n = grid.shape[-1]
    s = np.maximum(0.0, (np.arange(2 * n) + 0.5) / 2 - 0.5)
    i0 = np.minimum(n - 1, np.floor(s).astype(int))
    i1 = np.minimum(n - 1, i0 + 1)
    w = (s - i0).astype(f32)
    g = grid.astype(f32)
    rows = g[i0] * (1 - w)[:, None] + g[i1] * w[:, None]
    return (rows[:, i0] * (1 - w) + rows[:, i1] * w + f32(offset)).astype(f32)


def map_input(planes, n, card, cell=16):
    """Painted character map -> model input (sampler.js mapInput): planes = 4 x m x m (3 values x present, present)
    in map control units on 32 m cells, m = n / cell. Returns 6 x n x n (values x known, known per channel) or None."""
    rng = card["map_range"]
    coarse = card.get("map_coarse", 4)
    measured = card.get("map_measured_range") if card.get("map_units") == "minmax-v1" else None
    m = n // cell
    planes = np.asarray(planes, f32).reshape(4, m, m)
    present = np.clip(planes[3], 0, 1)
    if not (present > 0).any():
        return None
    k, p = coarse, math.ceil(m / coarse)
    pooled = np.zeros((4, p, p), f32)
    for py in range(p):
        for px in range(p):
            ys, xs = slice(py * k, min(m, py * k + k)), slice(px * k, min(m, px * k + k))
            w = present[ys, xs]
            painted = w > 0
            share = float(w[painted].sum())
            if share <= 0:
                continue
            for c in range(3):
                v = planes[c, ys, xs][painted] / w[painted]
                v = np.minimum(rng[1][c], np.maximum(rng[0][c], v))
                if measured:
                    v = measured[0][c] + v * (measured[1][c] - measured[0][c])
                pooled[c, py, px] = f32(float((v * w[painted]).sum()) / share)
            pooled[3, py, px] = 1
    scale = 1.0 / (k * cell)
    s = np.maximum(0.0, (np.arange(n) + 0.5) * scale - 0.5)
    i0 = np.minimum(p - 1, np.floor(s).astype(int))
    i1 = np.minimum(p - 1, i0 + 1)
    w = (s - i0).astype(f32)
    rows = pooled[:, i0] * (1 - w)[None, :, None] + pooled[:, i1] * w[None, :, None]
    full = rows[:, :, i0] * (1 - w) + rows[:, :, i1] * w
    return np.concatenate((full[:3], np.repeat(full[3:], 3, 0))).astype(f32)


def sample_morph(denoise, card, sculpt, tiles, seed, steps, churn, blur, planes=None, layers=None, push=None,
                 level=192.0, keep_detail=1.0, noise=None, on_start=None, on_step=None, is_cancelled=lambda: False):
    """One morph run on a tile grid (sampler.js sampleMorph). denoise(x, sigma, guide, map) -> estimate: x and the
    estimate W x W (W = 512 x pack), guide 512 x 512, map the window's 6 x 512 x 512 crop or None; the model's detail
    and coarseness are bound by the caller. sculpt: n x n heights (m), n = tiles per side x 384; tiles: row-major 0/1.
    on_start(base, offset, steps) first; on_step(index, effective) per step. Returns (heights, offset): heights on the
    1 m display grid (2n x 2n, absolute metres), or None when cancelled."""
    sculpt = np.asarray(sculpt, f32)
    n = sculpt.shape[0]
    side, m = n // TILE_CELLS, n + 2 * MARGIN
    spacing, taper = card["spacing"], card["taper"]
    pack = card.get("pack", 1)
    if pack not in (1, 2):
        raise ValueError("This model format is not supported")
    W, M = WINDOW * pack, m * pack
    lift = (lambda field: field) if pack == 1 else upsample_exact

    offset = float(sculpt.astype(np.float64).sum() / sculpt.size)
    heights = (sculpt - f32(offset)).astype(f32)
    if on_start:
        on_start(upsample2(heights, offset), offset, steps)

    model_sculpt = split(heights, spacing, blur, taper)
    keep, init = heights, None
    if push:
        keep = model_sculpt
        init = lift(reflect_pad(heights - model_sculpt, MARGIN))
    guide = reflect_pad(model_sculpt, MARGIN)
    full_map = None
    if planes is not None:
        full = map_input(planes, n, card, int(card["map_cell_m"] / spacing))
        if full is not None:
            full_map = reflect_pad(full, MARGIN)

    windows = [(ty * TILE_CELLS, tx * TILE_CELLS) for ty in range(side) for tx in range(side) if tiles[ty * side + tx]]
    r = ramp(W, OVERLAP * pack)
    weight = (r[:, None] * r[None, :]).astype(f32)
    total = np.zeros((M, M), f32)
    for wy, wx in windows:
        total[wy * pack:wy * pack + W, wx * pack:wx * pack + W] += weight
    total[total == 0] = 1
    guides = [np.ascontiguousarray(guide[y0:y0 + WINDOW, x0:x0 + WINDOW]) for y0, x0 in windows]
    maps = [None if full_map is None else np.ascontiguousarray(full_map[:, y0:y0 + WINDOW, x0:x0 + WINDOW])
            for y0, x0 in windows]
    single = len(windows) == 1 and m == WINDOW

    def denoise_canvas(state, sigma):
        if single:
            return denoise(state, sigma, guides[0], maps[0])
        out = np.zeros((M, M), f32)
        for (wy, wx), g, mp in zip(windows, guides, maps):
            y0, x0 = wy * pack, wx * pack
            estimate = denoise(np.ascontiguousarray(state[y0:y0 + W, x0:x0 + W]), sigma, g, mp)
            if is_cancelled():
                return None
            out[y0:y0 + W, x0:x0 + W] += estimate * weight
        return out / total

    random = np.random.Generator(np.random.PCG64(int(seed) & 0xFFFFFFFF))
    low, high = card["sigma_min"], card["sigma_max"]
    if push:
        high = max(low * 2, min(high, min(1000, max(8, push))))
    stop = 2.0 if push else None
    t = schedule(low, high, card["rho"], steps)
    effective = steps
    if stop is not None:
        effective = next((i + 1 for i in range(steps) if t[i + 1] < stop), steps)
    sd = card["sigma_data"]
    gamma = min(churn / steps, math.sqrt(2) - 1) if churn > 0 else 0.0
    start = noise if noise is not None else random.standard_normal((M, M), dtype=f32)
    x = ((init if init is not None else 0) + start * t[0]).astype(f32)
    # Churn noise is drawn on a background thread while the GPU runs the model (numpy and ONNX Runtime release the
    # GIL): one buffer ahead, in the same order as drawing it on demand, so a seed still gives the same terrain.
    churn_noise = _Prefetch(lambda: random.standard_normal((M, M), dtype=f32)) if gamma > 0 else None
    slope, proposal, work = (np.empty((M, M), f32) for _ in range(3))
    try:
        for i in range(steps):
            if is_cancelled():
                return None
            current, nxt = float(t[i]), float(t[i + 1])
            if gamma > 0 and sd * S_TMIN <= current <= sd * S_TMAX:
                raised = float(f32(current * (1 + gamma)))
                amount = f32(math.sqrt(raised * raised - current * current) * S_NOISE)
                fresh = churn_noise.take()
                fresh *= amount
                x += fresh
                current = raised
            d = denoise_canvas(x, current)
            if d is None or is_cancelled():
                return None
            if on_step:
                on_step(i, effective)
            if stop is not None and nxt < stop:
                x = d
                break
            h = f32(nxt - current)
            np.subtract(x, d, out=slope)                     # slope = (x - d) / sigma
            slope /= f32(current)
            np.multiply(slope, h, out=proposal)              # proposal = x + h slope
            proposal += x
            if i + 1 < steps:
                d2 = denoise_canvas(proposal, nxt)
                if d2 is None:
                    return None
                np.subtract(proposal, d2, out=work)          # x += h (slope + (proposal - d2) / next) / 2
                work /= f32(nxt)
                work += slope
                work *= h / f32(2)
                x += work
            else:
                x, proposal = proposal, x
    finally:
        if churn_noise:
            churn_noise.close()
    residual = x[MARGIN * pack:MARGIN * pack + n * pack, MARGIN * pack:MARGIN * pack + n * pack]
    result = (lift(keep) + residual).astype(f32)
    if pack > 1 and push:
        result = block_mean2(result)
    if not push and layers is not None:
        layers = np.asarray(layers, f32)
        coarse = split(layers, spacing, blur, taper)
        result = (result - lift(layers - coarse)).astype(f32)
    if push:
        a, b = split(result, spacing, level, taper), split(heights, spacing, level, taper)
        result = (a + f32(keep_detail) * (heights - b)).astype(f32)
    if pack > 1 and not push:
        return (result + f32(offset)).astype(f32), offset
    return upsample2(result, offset), offset
