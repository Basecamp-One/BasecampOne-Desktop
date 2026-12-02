"""Spectral filtering of square height grids: a numpy port of src/engine/spectral.js (same maths, vectorised).

A grid is filtered on its mirrored extension (half-sample symmetric): DCT-II along both axes, multiply by a radial
transfer function H(f) at f = |k| / (2 N spacing), DCT-III back. The DCTs use an N-point complex FFT with Makhoul's
reordering, as the JS does; computed in float64, returned as float32.
"""
import numpy as np


def _twiddle(n):
    k = np.arange(n)
    return np.exp(-1j * np.pi * k / (2 * n))


def dct2(x, axis):
    """Unnormalised DCT-II along `axis`: X_k = sum_j x_j cos(pi k (2j + 1) / 2n) (spectral.js dct2)."""
    x = np.moveaxis(np.asarray(x, np.float64), axis, -1)
    n = x.shape[-1]
    v = np.concatenate((x[..., 0::2], x[..., 1::2][..., ::-1]), axis=-1)
    out = (np.fft.fft(v, axis=-1) * _twiddle(n)).real
    return np.moveaxis(out, -1, axis)


def dct3(c, axis):
    """Inverse of dct2 along `axis` (spectral.js dct3)."""
    c = np.moveaxis(np.asarray(c, np.float64), axis, -1)
    n = c.shape[-1]
    shifted = np.zeros_like(c)
    shifted[..., 1:] = c[..., :0:-1]                               # X_{n-k}, X_n = 0
    w = np.conj(_twiddle(n))                                      # exp(+i pi k / 2n)
    v = np.fft.ifft(w * (c - 1j * shifted), axis=-1).real         # ifft includes 1/n
    out = np.empty_like(c)
    half = (n + 1) // 2
    out[..., 0::2] = v[..., :half]
    out[..., 1::2] = v[..., half:][..., ::-1]
    return np.moveaxis(out, -1, axis)


def radial_filter(grid, spacing, gain):
    """Filter an n x n grid with a radial transfer function gain(f) (vectorised, f in cycles per metre)."""
    grid = np.asarray(grid, np.float64)
    n = grid.shape[-1]
    work = dct2(dct2(grid, -1), -2)
    k = np.arange(n)
    f = np.hypot(k[:, None], k[None, :]) / (2 * n * spacing)
    work = work * gain(f)
    return dct3(dct3(work, -2), -1).astype(np.float32)


def split_gain(cutoff, taper):
    """Keeps wavelengths above cutoff * taper, removes those below cutoff / taper, raised cosine (log) between."""
    log = np.log(taper)

    def gain(f):
        with np.errstate(divide="ignore"):
            position = np.clip(np.log(1.0 / np.where(f > 0, f, 1.0) / cutoff) / log, -1, 1)
        return np.where(f <= 0, 1.0, 0.5 * (1 + np.sin(position * np.pi / 2)))
    return gain


def upsample_exact(grid, offset=0.0):
    """Exact 2x upsampling of an n x n cell-centred grid (research data.upsample2; spectral.js upsampleExact)."""
    grid = np.asarray(grid, np.float64)
    n = grid.shape[-1]
    coeffs = dct2(dct2(grid, -1), -2)                             # rows then columns, as the JS
    padded = np.zeros(coeffs.shape[:-2] + (2 * n, n))
    padded[..., :n, :] = 4 * coeffs
    fine = dct3(padded, -2)                                       # columns to 2n
    wide = np.zeros(fine.shape[:-1] + (2 * n,))
    wide[..., :n] = fine
    return (dct3(wide, -1) + offset).astype(np.float32)
