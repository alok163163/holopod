"""Deterministic offline L1.5 background/beam/floor-reflection cleaner for HP82-R2-2AV2-STRONG.

Preserves subject interior pixels verbatim in native BT.601 limited-range yuv420p,
removes the diagonal cool studio spotlight beam and glossy stage floor + shoe reflections
cut cleanly along the shoe contact shadow line, applies 1-2 px background-decontaminated
anti-aliased edge matting with motion-gated temporal stabilization, and encodes an MP4
conforming strictly to bare-pov-fan-c2.v1.json's matches_media contract.
"""
from __future__ import annotations

import argparse
from collections import deque
import hashlib
import json
import subprocess
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

W, H, N_FRAMES = 960, 960, 121
KEYFRAMES = (0, 36, 48, 60, 84, 120)
SAFE_CIRCLE_SCALE = 0.98


def scale_plane_centered(plane: np.ndarray, scale: float, fill: int, resample: Image.Resampling) -> np.ndarray:
    """Scale a 2D uint8 or float32 plane around its exact geometric center (W/2, H/2)."""
    h, w = plane.shape
    inv_s = 1.0 / scale
    cx, cy = w * 0.5, h * 0.5
    matrix = (inv_s, 0.0, cx * (1.0 - inv_s), 0.0, inv_s, cy * (1.0 - inv_s))
    mode = "F" if plane.dtype == np.float32 else "L"
    im = Image.fromarray(plane, mode=mode)
    out = im.transform((w, h), Image.Transform.AFFINE, matrix, resample=resample, fillcolor=fill)
    return np.asarray(out, dtype=plane.dtype)


def apply_centered_safe_scale(
    y_in: np.ndarray,
    u_in: np.ndarray,
    v_in: np.ndarray,
    alpha: np.ndarray,
    scale: float = SAFE_CIRCLE_SCALE,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Apply centered 98.0% safe-circle scaling and hard-lock exterior/MB#58 black without ringing."""
    # Resample Y with BICUBIC for crisp embroidery/eyes, U/V and alpha with BILINEAR (zero negative sidelobes).
    y_s = scale_plane_centered(y_in, scale, fill=16, resample=Image.Resampling.BICUBIC)
    u_s = scale_plane_centered(u_in, scale, fill=128, resample=Image.Resampling.BILINEAR)
    v_s = scale_plane_centered(v_in, scale, fill=128, resample=Image.Resampling.BILINEAR)
    a_s = np.clip(scale_plane_centered(alpha.astype(np.float32), scale, fill=0, resample=Image.Resampling.BILINEAR), 0.0, 1.0)

    # Hard-zero exterior pure black and MB#0..2 (y<48) / MB#58..59 (y>=928) to eliminate any resampling ringing.
    a_s[:48, :] = 0.0
    a_s[928:, :] = 0.0
    a_s[:, :200] = 0.0
    a_s[:, 805:] = 0.0

    y_out = np.clip(y_s, 16, 235).astype(np.uint8)
    # Clamp Y strictly inside resampled alpha support so BICUBIC sidelobes never leak into pure black.
    outside = a_s <= 0.008
    edge = (~outside) & (a_s < 0.995)
    y_out[outside] = 16
    if edge.any():
        max_edge_y = np.rint(16.0 + a_s[edge] * 219.0).astype(np.uint8)
        ye = np.minimum(y_out[edge], max_edge_y)
        ye[ye <= 17] = 16
        y_out[edge] = ye
    y_out[:48, :] = 16
    y_out[928:, :] = 16
    y_out[:, :200] = 16
    y_out[:, 805:] = 16

    # Neutral-lock every 2x2 chroma block whose 4 luma pixels are pure black (16) and MB#58..59 / y<48.
    all_black_uv = np.all(y_out.reshape(H // 2, 2, W // 2, 2) == 16, axis=(1, 3))
    u_out = np.clip(u_s, 16, 240).astype(np.uint8)
    v_out = np.clip(v_s, 16, 240).astype(np.uint8)
    u_out[all_black_uv] = 128
    v_out[all_black_uv] = 128
    u_out[:24, :] = 128
    v_out[:24, :] = 128
    u_out[464:, :] = 128
    v_out[464:, :] = 128
    return y_out, u_out, v_out, a_s


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def decode_video(ffmpeg: str, src: Path, pix_fmt: str) -> bytes:
    cmd = [
        ffmpeg,
        "-v",
        "error",
        "-nostdin",
        "-i",
        str(src),
        "-map",
        "0:v:0",
        "-an",
        "-threads",
        "1",
        "-f",
        "rawvideo",
        "-pix_fmt",
        pix_fmt,
        "pipe:1",
    ]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE)
    assert proc.stdout is not None
    raw = proc.stdout.read()
    ret = proc.wait()
    if ret != 0:
        raise RuntimeError(f"ffmpeg decode ({pix_fmt}) failed with code {ret}")
    return raw


def check_moov_before_mdat(path: Path) -> bool:
    order: list[bytes] = []
    total = path.stat().st_size
    with path.open("rb") as f:
        while hdr := f.read(8):
            if len(hdr) != 8:
                return False
            size = int.from_bytes(hdr[:4], "big")
            if size < 8 or f.tell() - 8 + size > total:
                return False
            order.append(hdr[4:])
            f.seek(size - 8, 1)
    return b"moov" in order and b"mdat" in order and order.index(b"moov") < order.index(b"mdat")


def masked_percentile_u8(arr_u8: np.ndarray, mask: np.ndarray, q: float = 0.35) -> np.ndarray:
    """Fast C-vectorized percentile along axis=0 over True mask entries."""
    filled = np.where(mask, arr_u8, 255)
    sorted_vals = np.sort(filled, axis=0)
    counts = mask.sum(axis=0)
    idx = np.clip((counts * q).astype(np.int32), 0, arr_u8.shape[0] - 1)
    return sorted_vals[idx, np.arange(arr_u8.shape[1])].astype(np.float32)


def estimate_background_model(rgb_frames: np.ndarray, yuv_y: np.ndarray, yuv_u: np.ndarray, yuv_v: np.ndarray):
    """Estimate smooth studio background RGB and YUV fields across the static camera canvas."""
    r = rgb_frames[..., 0].astype(np.int16)
    g = rgb_frames[..., 1].astype(np.int16)
    b = rgb_frames[..., 2].astype(np.int16)
    lum = (0.299 * r + 0.587 * g + 0.114 * b).astype(np.float32)

    # Pure background pixels are cool or dark neutral (never warm/green/high-luma subject).
    cool = (r - b <= 5) & (g - b <= 6) & (lum <= 98.0)
    cool[:, :48, :] = True
    cool[:, :, :208] = True
    cool[:, :, 796:] = True
    cool_count = cool.sum(axis=0)
    valid = cool_count >= 8

    # Compute masked 35th-percentile RGB only on valid pixels (C-vectorized, ~0.3s total).
    bg_rgb = np.full((H, W, 3), np.nan, dtype=np.float32)
    valid_flat = valid.ravel()
    cool_valid = cool.reshape(N_FRAMES, -1)[:, valid_flat]
    for c in range(3):
        ch_valid = rgb_frames[..., c].reshape(N_FRAMES, -1)[:, valid_flat]
        med_valid = masked_percentile_u8(ch_valid, cool_valid, 0.35)
        bg_c = np.full(H * W, np.nan, dtype=np.float32)
        bg_c[valid_flat] = med_valid
        bg_rgb[..., c] = bg_c.reshape(H, W)

    # Interpolate horizontally along each row across the always-occluded subject core.
    xs = np.arange(W, dtype=np.float32)
    for y in range(H):
        v = valid[y]
        if v.all():
            continue
        if v.any():
            vx = xs[v]
            for c in range(3):
                bg_rgb[y, :, c] = np.interp(xs, vx, bg_rgb[y, v, c])
        else:
            bg_rgb[y] = bg_rgb[max(0, y - 1)]

    # Smooth the background surface slightly to remove compression block noise.
    bg_smooth = np.zeros_like(bg_rgb)
    for c in range(3):
        im = Image.fromarray(np.clip(np.rint(bg_rgb[..., c]), 0, 255).astype(np.uint8), "L")
        bg_smooth[..., c] = np.asarray(im.filter(ImageFilter.GaussianBlur(radius=3)), dtype=np.float32)

    # Same for Y, U, V background (used for exact edge decontamination in native YUV420p).
    y_valid = yuv_y.reshape(N_FRAMES, -1)[:, valid_flat]
    bg_y_flat = np.full(H * W, np.nan, dtype=np.float32)
    bg_y_flat[valid_flat] = masked_percentile_u8(y_valid, cool_valid, 0.35)
    bg_y = bg_y_flat.reshape(H, W)
    for y in range(H):
        v = valid[y]
        if not v.all() and v.any():
            bg_y[y] = np.interp(xs, xs[v], bg_y[y, v])
        elif not v.any():
            bg_y[y] = bg_y[max(0, y - 1)]
    bg_y = np.asarray(
        Image.fromarray(np.clip(np.rint(bg_y), 16, 235).astype(np.uint8), "L").filter(
            ImageFilter.GaussianBlur(radius=3)
        ),
        dtype=np.float32,
    )

    cool_uv = cool[:, 0::2, 0::2] & cool[:, 1::2, 0::2] & cool[:, 0::2, 1::2] & cool[:, 1::2, 1::2]
    valid_uv = cool_uv.sum(axis=0) >= 8
    valid_uv_flat = valid_uv.ravel()
    cool_uv_valid = cool_uv.reshape(N_FRAMES, -1)[:, valid_uv_flat]
    xs_uv = np.arange(W // 2, dtype=np.float32)
    bg_uv = []
    for plane in (yuv_u, yuv_v):
        p_valid = plane.reshape(N_FRAMES, -1)[:, valid_uv_flat]
        med_flat = np.full((H // 2) * (W // 2), np.nan, dtype=np.float32)
        med_flat[valid_uv_flat] = masked_percentile_u8(p_valid, cool_uv_valid, 0.35)
        med = med_flat.reshape(H // 2, W // 2)
        for y in range(H // 2):
            v = valid_uv[y]
            if not v.all() and v.any():
                med[y] = np.interp(xs_uv, xs_uv[v], med[y, v])
            elif not v.any():
                med[y] = 128.0
        med = np.asarray(
            Image.fromarray(np.clip(np.rint(med), 16, 240).astype(np.uint8), "L").filter(
                ImageFilter.GaussianBlur(radius=2)
            ),
            dtype=np.float32,
        )
        bg_uv.append(med)

    return bg_smooth, bg_y, bg_uv[0], bg_uv[1]


def compute_contact_shadow_cut(frame_rgb: np.ndarray) -> np.ndarray:
    """Compute per-column contact-shadow cutoff row y_cut(x) separating shoe soles from floor reflections."""
    r = frame_rgb[..., 0].astype(np.float32)
    g = frame_rgb[..., 1].astype(np.float32)
    b = frame_rgb[..., 2].astype(np.float32)
    lum = 0.299 * r + 0.587 * g + 0.114 * b
    rb = r - b

    # Default ceiling: across all 121 frames, no shoe sole extends below y=935.
    y_cut = np.full(W, 935, dtype=np.int32)
    detected = np.zeros(W, dtype=bool)

    for x in range(280, 660):
        # Check if this column has a shoe sole/body in y=916..934.
        col_lum = lum[916:939, x]
        col_rb = rb[916:939, x]
        # Shoe body above y=934 has bright white sole (lum>75) or red shoe (rb>22 & lum>32).
        shoe_zone = (col_lum[:18] > 75.0) | ((col_rb[:18] > 22.0) & (col_lum[:18] > 32.0))
        if not shoe_zone.any():
            continue

        # Scan downward from y=927 to y=936 to locate the dark contact shadow valley beneath the white sole.
        # Note: y=923..924 is the red-upper-to-white-sole seam; scanning from y=928 avoids it completely.
        best_y = 935
        for y in range(928, 937):
            # Peak luminance in the sole immediately above y (y-5 .. y-1)
            above_peak = float(lum[max(924, y - 5):y, x].max())
            cur = float(lum[y, x])
            nxt = float(lum[min(H - 1, y + 1), x])
            # Contact shadow valley: sharp luminance drop beneath the sole before reflection rises.
            if above_peak >= 65.0 and (cur < 36.0 or (cur < 0.44 * above_peak and cur <= nxt + 6.0 and cur < 58.0)):
                best_y = y
                break
            if above_peak < 65.0 and cur < 28.0:
                best_y = y
                break
        y_cut[x] = best_y
        detected[x] = True

    # Median-smooth y_cut across contiguous shoe columns (radius=2) to eliminate 1-px notches.
    smoothed = y_cut.copy()
    for x in range(282, 658):
        if detected[x]:
            nbrs = [y_cut[k] for k in range(x - 2, x + 3) if detected[k]]
            if len(nbrs) >= 3:
                smoothed[x] = int(np.median(nbrs))
    return smoothed


def _geodesic_fill_roi(seed: np.ndarray, passable: np.ndarray, max_iters: int = 24) -> np.ndarray:
    """Exact 4-connected geodesic flood-fill via C-vectorized NumPy scanline sweeps (~10 ms)."""
    r = seed & passable
    h, w = passable.shape
    p = passable
    for _ in range(max_iters):
        prev_count = int(r.sum())
        # Downward & upward row sweeps
        for y in range(1, h):
            r[y] |= r[y - 1] & p[y]
        for y in range(h - 2, -1, -1):
            r[y] |= r[y + 1] & p[y]
        # Rightward & leftward column sweeps (contiguous on transposed view)
        rt = np.ascontiguousarray(r.T)
        pt = np.ascontiguousarray(p.T)
        for x in range(1, w):
            rt[x] |= rt[x - 1] & pt[x]
        for x in range(w - 2, -1, -1):
            rt[x] |= rt[x + 1] & pt[x]
        r = np.ascontiguousarray(rt.T)
        if int(r.sum()) == prev_count:
            break
    return r


def flood_fill_exterior(passable: np.ndarray) -> np.ndarray:
    """Exact 4-connected exterior flood fill from frame borders (fast vectorized ROI sweep)."""
    # Outside y in [44..939], x in [198..807] is guaranteed border-connected background.
    y0, y1, x0, x1 = 44, 940, 198, 808
    out = np.ones_like(passable, dtype=bool)
    p_roi = passable[y0:y1, x0:x1]
    seed = np.zeros_like(p_roi, dtype=bool)
    seed[0, :] = True
    seed[-1, :] = True
    seed[:, 0] = True
    seed[:, -1] = True
    out[y0:y1, x0:x1] = _geodesic_fill_roi(seed, p_roi)
    return out


def filter_small_components(mask: np.ndarray, min_area: int = 40) -> np.ndarray:
    """Fast connected-component area filter using vectorized geodesic fill for the main subject."""
    if not mask.any():
        return np.zeros_like(mask, dtype=bool)
    y0, y1, x0, x1 = 44, 940, 198, 808
    m_roi = mask[y0:y1, x0:x1]
    out = np.zeros_like(mask, dtype=bool)
    out_roi = np.zeros_like(m_roi, dtype=bool)

    # Seed main character interior points inside ROI
    seed = np.zeros_like(m_roi, dtype=bool)
    for gy, gx in ((480, 480), (300, 480), (650, 480), (500, 520)):
        if m_roi[gy - y0, gx - x0]:
            seed[gy - y0, gx - x0] = True
    if seed.any():
        main_comp = _geodesic_fill_roi(seed, m_roi)
        if int(main_comp.sum()) >= min_area:
            out_roi |= main_comp
        rem = m_roi & (~main_comp)
    else:
        rem = m_roi

    # Handle any tiny remaining disconnected blobs via lightweight BFS
    ys, xs = np.nonzero(rem)
    if ys.size > 0:
        rh, rw = rem.shape
        visited = np.zeros_like(rem, dtype=bool)
        for sy, sx in zip(ys.tolist(), xs.tolist()):
            if visited[sy, sx]:
                continue
            q = deque([(sy, sx)])
            visited[sy, sx] = True
            comp = [(sy, sx)]
            while q:
                cy, cx = q.popleft()
                for ny, nx in ((cy - 1, cx), (cy + 1, cx), (cy, cx - 1), (cy, cx + 1)):
                    if 0 <= ny < rh and 0 <= nx < rw and rem[ny, nx] and not visited[ny, nx]:
                        visited[ny, nx] = True
                        q.append((ny, nx))
                        comp.append((ny, nx))
            if len(comp) >= min_area:
                for cy, cx in comp:
                    out_roi[cy, cx] = True
    out[y0:y1, x0:x1] = out_roi
    return out


def build_frame_alpha(
    frame_rgb: np.ndarray,
    bg_rgb: np.ndarray,
    bg_lum: np.ndarray,
    bg_rb: np.ndarray,
    bg_gb: np.ndarray,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Compute crisp foreground binary mask, soft 1-2 px anti-aliased alpha, and y_cut."""
    f = frame_rgb.astype(np.float32)
    r, g, b = f[..., 0], f[..., 1], f[..., 2]
    lum = 0.299 * r + 0.587 * g + 0.114 * b
    rb = r - b
    gb = g - b
    warm = np.maximum(rb, gb)

    dlum = lum - bg_lum
    diff = f - bg_rgb
    color_dist = np.sqrt(np.sum(diff * diff, axis=2))
    warm_excess = np.maximum(rb - bg_rb, gb - bg_gb)

    y_cut = compute_contact_shadow_cut(frame_rgb)
    yy = np.arange(H, dtype=np.int32)[:, None]
    below_cut = yy >= y_cut[None, :]

    # Background-passable predicate for exterior flood-fill:
    # Matches dark backdrop, cool upper-right spotlight beam, glossy cool stage floor,
    # floor shadows near shoes, and everything below the contact shadow cut.
    bg_passable = (
        below_cut
        | ((warm <= 9.0) & (dlum <= 18.0) & (lum <= 98.0) & (color_dist <= 30.0))
        | ((yy >= 820) & (warm <= 8.0) & (lum <= 68.0))
        | ((yy >= 880) & (lum <= 32.0) & (rb <= 12.0) & (gb <= 8.0))
    )
    # Outer known pure-background frame border
    bg_passable[:46, :] = True
    bg_passable[:, :205] = True
    bg_passable[:, 800:] = True

    bg_ext = flood_fill_exterior(bg_passable)

    # Also catch any enclosed cool-blue-grey background pockets (e.g. between hair/arms/skirt/tassel cord
    # or the narrow enclosed gap between the two socks in standing frames).
    enclosed_bg = (
        (~bg_ext)
        & (~below_cut)
        & (warm <= 4.0)
        & (np.abs(dlum) <= 10.0)
        & (color_dist <= 16.0)
        & (lum <= 58.0)
    )
    enclosed_cool = enclosed_bg & ((b - r >= 2.0) | (lum <= 14.0))
    # Between-socks enclosed floor pocket (y=835..915): socks have lum>=70 or R-B>=12; floor gap is neutral grey <=62.
    enclosed_socks_gap = (~bg_ext) & (~below_cut) & (yy >= 835) & (yy <= 915) & (warm <= 4.0) & (lum <= 62.0)
    enclosed_cool = enclosed_cool | enclosed_socks_gap
    # Exclude face/jacket/eye interior bounding zone (y=180..540, x=370..620)
    enclosed_cool[180:540, 370:620] = False
    if enclosed_cool.any():
        enclosed_clean = filter_small_components(enclosed_cool, min_area=20)
        bg_mask = bg_ext | enclosed_clean
    else:
        bg_mask = bg_ext

    fg_bin = ~bg_mask
    fg_bin = filter_small_components(fg_bin, min_area=40)

    # Morphological core (eroded 2 px -> 100% untouched interior) and 1 px outer dilation.
    fg_u8 = (fg_bin.astype(np.uint8)) * 255
    fg_im = Image.fromarray(fg_u8, mode="L")
    fg_core = np.asarray(fg_im.filter(ImageFilter.MinFilter(5))) == 255
    fg_dil1 = np.asarray(fg_im.filter(ImageFilter.MaxFilter(3))) == 255

    # Soft anti-aliased alpha strictly confined to the 1-2 px transition ring (fg_dil1 & ~fg_core).
    blur_alpha = np.asarray(fg_im.filter(ImageFilter.GaussianBlur(radius=0.85)), dtype=np.float32) / 255.0

    # Local foreground evidence strength for clean anti-aliased edge ramp without chewing bright rims.
    ev_dist = np.clip((color_dist - 10.0) / 26.0, 0.0, 1.0)
    ev_warm = np.clip((warm_excess - 8.0) / 22.0, 0.0, 1.0)
    ev_lum = np.clip((dlum - 8.0) / 28.0, 0.0, 1.0)
    fg_ev = np.maximum.reduce([ev_dist, ev_warm, ev_lum])

    # Blend spatial AA with photometric foreground evidence inside the 1-2 px ring.
    ring_alpha = np.where(
        fg_bin,
        np.clip(0.55 * blur_alpha + 0.45 * np.maximum(blur_alpha, fg_ev), 0.15, 1.0),
        np.clip(blur_alpha * fg_ev * 0.85, 0.0, 0.65),
    )

    alpha = np.zeros((H, W), dtype=np.float32)
    alpha[fg_dil1] = ring_alpha[fg_dil1]
    alpha[fg_core] = 1.0

    # Crisp 1 px shoe-sole bottom termination right at y_cut (zero reflection leak!).
    alpha[below_cut] = 0.0
    # Soften only the single pixel row immediately above y_cut if it is already dim contact shadow.
    at_cut_minus1 = yy == (y_cut[None, :] - 1)
    dim_sole_edge = at_cut_minus1 & fg_bin & (lum < 55.0)
    alpha[dim_sole_edge] = np.minimum(alpha[dim_sole_edge], np.clip((lum[dim_sole_edge] - 12.0) / 43.0, 0.0, 1.0))

    # Hard perimeter / floor pure-black safety envelope (well away from character: y<48, x<200, x>805, y>=936).
    alpha[:48, :] = 0.0
    alpha[:, :200] = 0.0
    alpha[:, 805:] = 0.0
    alpha[936:, :] = 0.0

    return fg_core, alpha, y_cut


def apply_temporal_edge_smoothing(alphas: np.ndarray, cores: np.ndarray, rgb_frames: np.ndarray) -> np.ndarray:
    """Motion-gated 3-frame temporal smoothing strictly on the 1-2 px boundary ring."""
    out = alphas.copy()
    for t in range(1, N_FRAMES - 1):
        # Identify narrow boundary band across t-1, t, t+1
        a_prev, a_cur, a_next = alphas[t - 1], alphas[t], alphas[t + 1]
        band = (~cores[t]) & ((a_prev > 0.0) | (a_cur > 0.0) | (a_next > 0.0))
        if not band.any():
            continue
        f_cur = rgb_frames[t].astype(np.int16)
        dm_prev = np.abs(f_cur - rgb_frames[t - 1].astype(np.int16)).max(axis=2)
        dm_next = np.abs(f_cur - rgb_frames[t + 1].astype(np.int16)).max(axis=2)
        # Gate temporal blend weight by local inter-frame stability (no ghosting on moving hands/tassel).
        w_prev = np.where(dm_prev < 18, 0.20 * (1.0 - dm_prev / 18.0), 0.0)
        w_next = np.where(dm_next < 18, 0.20 * (1.0 - dm_next / 18.0), 0.0)
        w_cur = 1.0 - w_prev - w_next
        blended = w_prev * a_prev + w_cur * a_cur + w_next * a_next
        # Keep strict 0 where current frame is below y=936 cutoff or zero-evidence outside band
        blended[a_cur == 0.0] = np.where(blended[a_cur == 0.0] < 0.08, 0.0, blended[a_cur == 0.0])
        out[t, band] = blended[band]
        out[t, cores[t]] = 1.0
        out[t, :48, :] = 0.0
        out[t, :, :200] = 0.0
        out[t, :, 805:] = 0.0
        out[t, 936:, :] = 0.0
    return out


def composite_yuv420_frame(
    y_in: np.ndarray,
    u_in: np.ndarray,
    v_in: np.ndarray,
    alpha: np.ndarray,
    bg_y: np.ndarray,
    bg_u: np.ndarray,
    bg_v: np.ndarray,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Composite over exact limited-range black (16, 128, 128) with verbatim interior pass-through."""
    # Y plane: exact original where alpha == 1, exact 16 where alpha == 0,
    # background-decontaminated matting on 0 < alpha < 1.
    y_out = np.full_like(y_in, 16)
    core = alpha >= 0.999
    edge = (alpha > 0.001) & (~core)
    y_out[core] = y_in[core]
    if edge.any():
        yi = y_in[edge].astype(np.float32) - 16.0
        yb = bg_y[edge] - 16.0
        a = alpha[edge]
        # Exact re-composite over black: alpha * F' = I' - (1 - alpha) * B'
        fg_over_black = yi - (1.0 - a) * yb
        # Smooth floor near alpha -> 0 so faint background residuals never survive as halo.
        taper = np.minimum(1.0, a / 0.25)
        val = np.clip(fg_over_black * taper, 0.0, np.minimum(yi, a * 219.0))
        y_edge = np.rint(16.0 + val).astype(np.uint8)
        y_edge[y_edge <= 17] = 16
        y_out[edge] = y_edge

    # U, V planes (480x480): exact original where all 4 pixels in 2x2 block are core,
    # exact 128 where all 4 pixels are black, background-decontaminated chroma on edge blocks.
    a4 = alpha.reshape(H // 2, 2, W // 2, 2)
    all_core = np.all(a4 >= 0.999, axis=(1, 3))
    all_black = np.all(y_out.reshape(H // 2, 2, W // 2, 2) == 16, axis=(1, 3))
    a_uv = a4.mean(axis=(1, 3))
    edge_uv = (~all_core) & (~all_black)

    u_out = np.full_like(u_in, 128)
    v_out = np.full_like(v_in, 128)
    u_out[all_core] = u_in[all_core]
    v_out[all_core] = v_in[all_core]
    if edge_uv.any():
        au = a_uv[edge_uv]
        taper = np.minimum(1.0, au / 0.30)
        ui = u_in[edge_uv].astype(np.float32) - 128.0
        vi = v_in[edge_uv].astype(np.float32) - 128.0
        ub = bg_u[edge_uv] - 128.0
        vb = bg_v[edge_uv] - 128.0
        # Remove (1 - alpha) * cool_bg chroma spill on edge blocks
        u_clean = (ui - (1.0 - au) * ub) * taper
        v_clean = (vi - (1.0 - au) * vb) * taper
        # Prevent over-shooting sign or exceeding original magnitude on edge
        u_out[edge_uv] = np.clip(np.rint(128.0 + u_clean), 16, 240).astype(np.uint8)
        v_out[edge_uv] = np.clip(np.rint(128.0 + v_clean), 16, 240).astype(np.uint8)

    return y_out, u_out, v_out


def encode_yuv420_mp4(ffmpeg: str, y_planes: np.ndarray, u_planes: np.ndarray, v_planes: np.ndarray, out_mp4: Path) -> None:
    cmd = [
        ffmpeg,
        "-loglevel",
        "error",
        "-nostdin",
        "-y",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "yuv420p",
        "-s",
        f"{W}x{H}",
        "-r",
        "24",
        "-i",
        "pipe:0",
        "-map_metadata",
        "-1",
        "-an",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-profile:v",
        "high",
        "-crf",
        "6",
        "-x264-params",
        "no-deblock=1",
        "-threads",
        "4",
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "+faststart",
        "-f",
        "mp4",
        str(out_mp4),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    assert proc.stdin is not None
    try:
        for i in range(N_FRAMES):
            proc.stdin.write(y_planes[i].tobytes())
            proc.stdin.write(u_planes[i].tobytes())
            proc.stdin.write(v_planes[i].tobytes())
        proc.stdin.close()
        if proc.wait() != 0:
            raise RuntimeError("ffmpeg encode failed")
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()


def make_verify_images(
    l1_rgb: np.ndarray,
    l15_rgb: np.ndarray,
    cores: np.ndarray,
    verify_dir: Path,
) -> None:
    verify_dir.mkdir(parents=True, exist_ok=True)

    # Helper to apply matching 98% scale to L1 RGB solely for aligned diff heatmap visualization.
    def scale_rgb_centered(arr: np.ndarray, scale: float = SAFE_CIRCLE_SCALE) -> np.ndarray:
        inv_s = 1.0 / scale
        c = W * 0.5
        matrix = (inv_s, 0.0, c * (1.0 - inv_s), 0.0, inv_s, c * (1.0 - inv_s))
        im = Image.fromarray(arr, mode="RGB").transform(
            (W, H), Image.Transform.AFFINE, matrix, resample=Image.Resampling.BILINEAR, fillcolor=(0, 0, 0)
        )
        return np.asarray(im, dtype=np.uint8)

    # 1. compare_L1_vs_L15_keyframes.png (6 keyframes x 4 rows: L1, L1.5 98%, L1.5 10x Boost, |L1(98%)-L1.5| 4x Diff)
    thumb = 320
    pad_h = 22
    cols = len(KEYFRAMES)
    canvas = Image.new("RGB", (cols * thumb, 4 * (thumb + pad_h)), (12, 12, 12))
    draw = ImageDraw.Draw(canvas)
    row_labels = [
        "L1 Orig",
        "L1.5 Clean (98%)",
        "L1.5 10x Dark Boost",
        "|L1(98%) - L1.5| 4x Diff",
    ]
    for ci, fi in enumerate(KEYFRAMES):
        o = l1_rgb[fi]
        o_scaled = scale_rgb_centered(o)
        c = l15_rgb[fi]
        boost = np.clip(c.astype(np.int32) * 10, 0, 255).astype(np.uint8)
        diff = np.clip(np.abs(o_scaled.astype(np.int32) - c.astype(np.int32)) * 4, 0, 255).astype(np.uint8)
        imgs = [o, c, boost, diff]
        for ri, arr in enumerate(imgs):
            ox = ci * thumb
            oy = ri * (thumb + pad_h)
            draw.text((ox + 6, oy + 4), f"F{fi:03d}  {row_labels[ri]}", fill=(235, 235, 235))
            im = Image.fromarray(arr).resize((thumb, thumb), Image.Resampling.BILINEAR)
            canvas.paste(im, (ox, oy + pad_h))
    canvas.save(verify_dir / "compare_L1_vs_L15_keyframes.png", compress_level=2)

    # Helper for 3x nearest-neighbour edge zoom grids (L1 Orig, L1.5 98% Clean, L1.5 6x Dark Boost)
    def save_3x_grid(filename: str, panels: list[tuple[str, int, tuple[int, int, int, int]]]) -> None:
        rows = []
        for title, fi, (x0, y0, x1, y1) in panels:
            cw, ch = x1 - x0, y1 - y0
            o_crop = l1_rgb[fi, y0:y1, x0:x1]
            c_crop = l15_rgb[fi, y0:y1, x0:x1]
            b_crop = np.clip(c_crop.astype(np.int32) * 6, 0, 255).astype(np.uint8)
            row = Image.new("RGB", (3 * cw * 3 + 8, ch * 3 + 24), (16, 16, 16))
            d = ImageDraw.Draw(row)
            for idx, (tag, arr) in enumerate([("L1 Orig", o_crop), ("L1.5 98% Clean", c_crop), ("L1.5 6x Boost", b_crop)]):
                px = idx * (cw * 3 + 4)
                d.text((px + 4, 4), f"{title} | F{fi:03d} | {tag} (3x)", fill=(240, 240, 240))
                row.paste(Image.fromarray(arr).resize((cw * 3, ch * 3), Image.Resampling.NEAREST), (px, 24))
            rows.append(row)
        max_w = max(r.width for r in rows)
        total_h = sum(r.height for r in rows) + 4 * (len(rows) - 1)
        out_img = Image.new("RGB", (max_w, total_h), (8, 8, 8))
        y_off = 0
        for r in rows:
            out_img.paste(r, (0, y_off))
            y_off += r.height + 4
        out_img.save(verify_dir / filename, compress_level=2)

    # 2. zoom_top_hair_beam_edge.png (antennae, hair buns, top-right hair vs cleaned beam)
    save_3x_grid(
        "zoom_top_hair_beam_edge.png",
        [
            ("Top Antennae & Beam", 0, (340, 40, 740, 225)),
            ("Side-Turn Top & Beam", 48, (340, 40, 740, 225)),
            ("Worst Beam Frame", 65, (340, 40, 740, 225)),
        ],
    )

    # 3. zoom_shoes_socks_floor_edge.png (standing + side-step shoes/socks/soles vs cleaned reflection & MB#58 clear)
    save_3x_grid(
        "zoom_shoes_socks_floor_edge.png",
        [
            ("Standing Pose Shoes", 0, (380, 830, 600, 960)),
            ("Side-Step Pose Shoes", 48, (295, 830, 615, 960)),
            ("Mid-Step Pose Shoes", 60, (295, 830, 615, 960)),
            ("End Loop Pose Shoes", 120, (380, 830, 600, 960)),
        ],
    )

    # 4. zoom_sleeves_ribbons_edge.png (white fur cuffs, red ribbons, yellow tassel cord)
    save_3x_grid(
        "zoom_sleeves_ribbons_edge.png",
        [
            ("Sleeves & Ribbons Front", 0, (240, 210, 730, 560)),
            ("Extended Sleeve & Hand", 48, (470, 260, 800, 550)),
            ("Swinging Tassel & Skirt", 48, (220, 560, 540, 855)),
        ],
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--out-dir", required=True, type=Path)
    parser.add_argument("--ffmpeg", default="ffmpeg")
    parser.add_argument("--ffprobe", default="ffprobe")
    args = parser.parse_args()

    t0 = time.perf_counter()
    args.out_dir.mkdir(parents=True, exist_ok=True)
    verify_dir = args.out_dir / "verify"
    out_mp4 = args.out_dir / "HP82-L15-clean-black.mp4"

    # 1. Decode source RGB24 and native YUV420P
    raw_rgb = decode_video(args.ffmpeg, args.source, "rgb24")
    rgb_frames = np.frombuffer(raw_rgb, np.uint8).reshape(N_FRAMES, H, W, 3)

    raw_yuv = decode_video(args.ffmpeg, args.source, "yuv420p")
    frame_yuv_bytes = W * H * 3 // 2
    yuv_buf = np.frombuffer(raw_yuv, np.uint8).reshape(N_FRAMES, frame_yuv_bytes)
    y_in = yuv_buf[:, : W * H].reshape(N_FRAMES, H, W)
    u_in = yuv_buf[:, W * H : W * H + (W // 2) * (H // 2)].reshape(N_FRAMES, H // 2, W // 2)
    v_in = yuv_buf[:, W * H + (W // 2) * (H // 2) :].reshape(N_FRAMES, H // 2, W // 2)

    # 2. Estimate smooth studio background field
    bg_rgb, bg_y, bg_u, bg_v = estimate_background_model(rgb_frames, y_in, u_in, v_in)
    bg_lum = 0.299 * bg_rgb[..., 0] + 0.587 * bg_rgb[..., 1] + 0.114 * bg_rgb[..., 2]
    bg_rb = bg_rgb[..., 0] - bg_rgb[..., 2]
    bg_gb = bg_rgb[..., 1] - bg_rgb[..., 2]

    # 3. Per-frame segmentation & soft alpha
    alphas = np.zeros((N_FRAMES, H, W), dtype=np.float32)
    cores = np.zeros((N_FRAMES, H, W), dtype=bool)
    y_cuts = np.zeros((N_FRAMES, W), dtype=np.int32)
    for t in range(N_FRAMES):
        cores[t], alphas[t], y_cuts[t] = build_frame_alpha(rgb_frames[t], bg_rgb, bg_lum, bg_rb, bg_gb)

    # 4. Motion-gated temporal smoothing on the 1-2 px boundary ring
    alphas = apply_temporal_edge_smoothing(alphas, cores, rgb_frames)

    # 5. Composite in native yuv420p (1:1 interior verbatim passthrough), then apply 98.0% centered safe-circle scale
    y_comp = np.empty_like(y_in)
    u_comp = np.empty_like(u_in)
    v_comp = np.empty_like(v_in)
    for t in range(N_FRAMES):
        y_comp[t], u_comp[t], v_comp[t] = composite_yuv420_frame(
            y_in[t], u_in[t], v_in[t], alphas[t], bg_y, bg_u, bg_v
        )

    # Verify pre-scale interior verbatim identity in native YUV420p
    pre_scale_core_y_max_diff = int(np.max(np.abs(y_comp.astype(np.int16) - y_in.astype(np.int16))[cores]))

    # Apply centered 98.0% safe-circle scaling around (480, 480) to keep antennae y>=60 and shoe soles y<=926 (clear of MB#58 y=928..943)
    y_out = np.empty_like(y_in)
    u_out = np.empty_like(u_in)
    v_out = np.empty_like(v_in)
    cores_scaled = np.zeros_like(cores)
    for t in range(N_FRAMES):
        y_out[t], u_out[t], v_out[t], a_s = apply_centered_safe_scale(
            y_comp[t], u_comp[t], v_comp[t], alphas[t], scale=SAFE_CIRCLE_SCALE
        )
        cores_scaled[t] = a_s >= 0.995

    pre_enc_border = {
        "top45_max_limited_y": int(y_out[:, :45, :].max()),
        "left24_max_limited_y": int(y_out[:, :, :24].max()),
        "right24_max_limited_y": int(y_out[:, :, -24:].max()),
        "perimeter_max_limited_y": int(max(y_out[:, :45, :].max(), y_out[:, :, :24].max(), y_out[:, :, -24:].max())),
        "floor_bot20_mid_max_limited_y": int(y_out[:, -20:, 240:720].max()),
        "below_y928_max_limited_y": int(y_out[:, 928:, :].max()),
        "below_y928_uv_max_abs_dev": int(
            max(
                np.abs(u_out[:, 464:, :].astype(np.int16) - 128).max(),
                np.abs(v_out[:, 464:, :].astype(np.int16) - 128).max(),
            )
        ),
    }

    # 6. Encode compliant H.264 High MP4
    encode_yuv420_mp4(args.ffmpeg, y_out, u_out, v_out, out_mp4)
    processing_s = round(time.perf_counter() - t0, 3)

    # 7. Decode back L1.5 MP4 (both YUV420p and RGB24) to measure true post-encode metrics
    dec_yuv_raw = decode_video(args.ffmpeg, out_mp4, "yuv420p")
    dec_yuv = np.frombuffer(dec_yuv_raw, np.uint8).reshape(N_FRAMES, frame_yuv_bytes)
    l15_y = dec_yuv[:, : W * H].reshape(N_FRAMES, H, W)
    l15_u = dec_yuv[:, W * H : W * H + (W // 2) * (H // 2)].reshape(N_FRAMES, H // 2, W // 2)
    l15_v = dec_yuv[:, W * H + (W // 2) * (H // 2) :].reshape(N_FRAMES, H // 2, W // 2)

    dec_rgb_raw = decode_video(args.ffmpeg, out_mp4, "rgb24")
    l15_rgb = np.frombuffer(dec_rgb_raw, np.uint8).reshape(N_FRAMES, H, W, 3)

    # Measure decoded subject vertical/horizontal bounds across all 121 frames (Y > 20)
    nz_y = np.where((l15_y > 20).any(axis=(0, 2)))[0]
    nz_x = np.where((l15_y > 20).any(axis=(0, 1)))[0]
    subj_y_min, subj_y_max = int(nz_y[0]), int(nz_y[-1])
    subj_x_min, subj_x_max = int(nz_x[0]), int(nz_x[-1])

    # Compute L1 vs L1.5 border/floor/interior/temporal metrics across all 121 frames
    def border_stats(y_arr: np.ndarray, rgb_arr: np.ndarray) -> dict:
        top45 = int(y_arr[:, :45, :].max())
        left24 = int(y_arr[:, :, :24].max())
        right24 = int(y_arr[:, :, -24:].max())
        perim = max(top45, left24, right24)
        floor20 = int(y_arr[:, -20:, 240:720].max())
        floor_full = int(y_arr[:, -20:, :].max())
        below928_y_max = int(y_arr[:, 928:, :].max())
        below928_rgb_max = int(rgb_arr[:, 928:, :].max())
        below928_nonblack = int(np.count_nonzero(rgb_arr[:, 928:, :].max(axis=3) > 0))
        refl_rgb_max = int(rgb_arr[:, 936:, :].max())
        refl_nonblack = int(np.count_nonzero(rgb_arr[:, 936:, :].max(axis=3) > 0))
        perim_rgb_nonblack = int(
            np.count_nonzero(rgb_arr[:, :45, :].max(axis=3) > 0)
            + np.count_nonzero(rgb_arr[:, -20:, :].max(axis=3) > 0)
            + np.count_nonzero(rgb_arr[:, 45:-20, :24].max(axis=3) > 0)
            + np.count_nonzero(rgb_arr[:, 45:-20, -24:].max(axis=3) > 0)
        )
        return {
            "top45_max_limited_y": top45,
            "left24_max_limited_y": left24,
            "right24_max_limited_y": right24,
            "perimeter_max_limited_y": perim,
            "floor_bot20_mid_max_limited_y": floor20,
            "floor_bot20_full_max_limited_y": floor_full,
            "below_y928_max_limited_y": below928_y_max,
            "below_y928_max_rgb": below928_rgb_max,
            "below_y928_nonblack_px_total": below928_nonblack,
            "below_y936_max_rgb": refl_rgb_max,
            "below_y936_nonblack_px_total": refl_nonblack,
            "perimeter_nonblack_rgb_px_total": perim_rgb_nonblack,
        }

    l1_stats = border_stats(y_in, rgb_frames)
    l15_stats = border_stats(l15_y, l15_rgb)

    # Interior fidelity: compare pre-encode scaled core vs decoded L1.5 core, plus L1 core mean vs L1.5 core mean
    core_diff_y_enc = np.abs(l15_y.astype(np.int16) - y_out.astype(np.int16))[cores_scaled]
    core_luma_l1 = (
        0.299 * rgb_frames[..., 0] + 0.587 * rgb_frames[..., 1] + 0.114 * rgb_frames[..., 2]
    )[cores]
    core_luma_l15 = (
        0.299 * l15_rgb[..., 0] + 0.587 * l15_rgb[..., 1] + 0.114 * l15_rgb[..., 2]
    )[cores_scaled]

    # Temporal smoothness check
    l1_trace = [float(y_in[i, ::8, ::8].mean()) for i in range(N_FRAMES)]
    l15_trace = [float(l15_y[i, ::8, ::8].mean()) for i in range(N_FRAMES)]
    l15_rgb_trace = [float(l15_rgb[i, ::8, ::8].mean()) for i in range(N_FRAMES)]

    # Probe encoded MP4
    probe_json = json.loads(
        subprocess.check_output(
            [
                args.ffprobe,
                "-v",
                "error",
                "-show_entries",
                "format=format_name,size,duration:stream=codec_type,codec_name,profile,width,height,pix_fmt,r_frame_rate,avg_frame_rate,nb_frames",
                "-of",
                "json",
                str(out_mp4),
            ]
        )
    )
    moov_first = check_moov_before_mdat(out_mp4)

    # Generate all 4 verification images
    make_verify_images(rgb_frames, l15_rgb, cores_scaled, verify_dir)

    metrics = {
        "taskId": "HP82-L15-CLEAN-25",
        "safeCircleScale": {
            "scaleFactor": SAFE_CIRCLE_SCALE,
            "centerXY": [480.0, 480.0],
            "decodedSubjectYRangeGt20": [subj_y_min, subj_y_max],
            "decodedSubjectXRangeGt20": [subj_x_min, subj_x_max],
            "antennaeMinYGe60": subj_y_min >= 60,
            "shoeSolesMaxYLe926": subj_y_max <= 926,
            "macroblock58ClearYGe928": l15_stats["below_y928_max_limited_y"] <= 16 and l15_stats["below_y928_max_rgb"] == 0,
        },
        "sourceRef": {
            "filename": args.source.name,
            "sizeBytes": args.source.stat().st_size,
            "sha256": sha256_file(args.source),
        },
        "outputRef": {
            "relativePath": "validation/8.2-round2-qc/l15-clean-black/HP82-L15-clean-black.mp4",
            "filename": out_mp4.name,
            "sizeBytes": out_mp4.stat().st_size,
            "sha256": sha256_file(out_mp4),
            "moovBeforeMdat": moov_first,
            "ffprobe": probe_json,
        },
        "processingSeconds": processing_s,
        "totalSeconds": round(time.perf_counter() - t0, 3),
        "borderAndFloorBeforeL1": l1_stats,
        "borderAndFloorPreEncodeL15": pre_enc_border,
        "borderAndFloorAfterL15": l15_stats,
        "subjectInteriorFidelity": {
            "preScaleCorePixelsTotalAcross121f": int(cores.sum()),
            "preScaleCoreYMaxAbsDiff": pre_scale_core_y_max_diff,
            "scaledCorePixelsTotalAcross121f": int(cores_scaled.sum()),
            "scaledCorePixelsMeanPerFrame": round(float(cores_scaled.sum() / N_FRAMES), 1),
            "postEncodeScaledCoreYMAD": round(float(core_diff_y_enc.mean()), 4),
            "coreLumaMeanL1": round(float(core_luma_l1.mean()), 4),
            "coreLumaMeanL15": round(float(core_luma_l15.mean()), 4),
            "coreLumaMeanDrift": round(float(core_luma_l15.mean() - core_luma_l1.mean()), 4),
        },
        "contactShadowCutSummary": {
            "shoeColumnsYCutMin": int(y_cuts[:, 280:660].min()),
            "shoeColumnsYCutMedian": float(np.median(y_cuts[:, 280:660])),
            "shoeColumnsYCutMax": int(y_cuts[:, 280:660].max()),
        },
        "temporal": {
            "l1PeakInterframeYDelta": round(float(np.max(np.abs(np.diff(l1_trace)))), 4),
            "l15PeakInterframeYDelta": round(float(np.max(np.abs(np.diff(l15_trace)))), 4),
            "l15PeakInterframeRGBDelta": round(float(np.max(np.abs(np.diff(l15_rgb_trace)))), 4),
        },
        "hardChecks": {
            "preEncodePerimeterAndFloorMaxYLe16": (
                pre_enc_border["perimeter_max_limited_y"] <= 16
                and pre_enc_border["floor_bot20_mid_max_limited_y"] <= 16
                and pre_enc_border["below_y928_max_limited_y"] <= 16
                and pre_enc_border["below_y928_uv_max_abs_dev"] == 0
            ),
            "postEncodePerimeterMaxLimitedYLe16": l15_stats["perimeter_max_limited_y"] <= 16,
            "postEncodeFloorMaxLimitedYLe16": l15_stats["floor_bot20_mid_max_limited_y"] <= 16,
            "postEncodeBelowY928PureBlack": l15_stats["below_y928_max_rgb"] == 0,
            "postEncodePerimeterPureBlackRgb": l15_stats["perimeter_nonblack_rgb_px_total"] == 0,
            "antennaeMinYGe60": subj_y_min >= 60,
            "shoeSolesMaxYLe926": subj_y_max <= 926,
            "preScaleInteriorZeroDrift": pre_scale_core_y_max_diff == 0,
            "moovBeforeMdat": moov_first,
        },
        "verifyImages": [
            "validation/8.2-round2-qc/l15-clean-black/verify/compare_L1_vs_L15_keyframes.png",
            "validation/8.2-round2-qc/l15-clean-black/verify/zoom_top_hair_beam_edge.png",
            "validation/8.2-round2-qc/l15-clean-black/verify/zoom_shoes_socks_floor_edge.png",
            "validation/8.2-round2-qc/l15-clean-black/verify/zoom_sleeves_ribbons_edge.png",
        ],
    }

    (args.out_dir / "l15-metrics.json").write_text(json.dumps(metrics, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "sizeBytes": metrics["outputRef"]["sizeBytes"],
        "sha256": metrics["outputRef"]["sha256"],
        "processingSeconds": metrics["processingSeconds"],
        "safeCircleScale": metrics["safeCircleScale"],
        "hardChecks": metrics["hardChecks"],
        "borderAfter": metrics["borderAndFloorAfterL15"],
        "interior": metrics["subjectInteriorFidelity"],
        "temporal": metrics["temporal"],
    }, indent=2))


if __name__ == "__main__":
    main()
