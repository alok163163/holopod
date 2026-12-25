#!/usr/bin/env python3
"""
Offline deterministic generator for HoloPod 8.1 single-variable control clips:
  - EXP-001-black-bg.mp4: removes overhead studio beam & dark-gray backdrop/corners
    while preserving 100% of character silhouette and the lit floor/reflections (y >= 855).
  - EXP-002-black-bg-no-reflection.mp4: built strictly on EXP-001, additionally removes
    the floor light pool, contact shadows, and mirror reflections while preserving both
    red embroidered shoes, white soles, and white socks.

Pure offline stdlib + numpy + Pillow + matplotlib + local ffmpeg/ffprobe.
No network access, no external APIs, no hardcoded private paths.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from collections import deque
from pathlib import Path
from typing import Any, Dict, List, Tuple

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from PIL import Image, ImageDraw, ImageFilter


# Exact white-jacket ROIs matching 8.1 first-order QC reference
WHITE_JACKET_ROIS: Dict[int, Tuple[int, int, int, int]] = {
    0: (390, 390, 560, 535),
    36: (420, 385, 650, 520),
    48: (410, 385, 660, 525),
    60: (415, 385, 655, 525),
    84: (395, 390, 570, 535),
    120: (390, 390, 560, 535),
}

KEYFRAMES: List[int] = [0, 24, 40, 60, 84, 120]


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def check_faststart_moov_before_mdat(path: Path) -> bool:
    """Inspect top-level MP4 boxes to confirm moov appears before mdat (+faststart)."""
    moov_pos = None
    mdat_pos = None
    pos = 0
    size = path.stat().st_size
    with path.open("rb") as f:
        while pos + 8 <= size:
            f.seek(pos)
            header = f.read(8)
            if len(header) < 8:
                break
            box_size = int.from_bytes(header[:4], "big")
            box_type = header[4:8].decode("latin1", errors="replace")
            if box_size == 1:
                ext = f.read(8)
                box_size = int.from_bytes(ext, "big")
            elif box_size == 0:
                box_size = size - pos
            if box_type == "moov" and moov_pos is None:
                moov_pos = pos
            elif box_type == "mdat" and mdat_pos is None:
                mdat_pos = pos
            if box_size < 8:
                break
            pos += box_size
    return moov_pos is not None and mdat_pos is not None and moov_pos < mdat_pos


def probe_video(ffprobe_bin: str, path: Path) -> Dict[str, Any]:
    cmd = [
        ffprobe_bin,
        "-v",
        "error",
        "-show_format",
        "-show_streams",
        "-of",
        "json",
        str(path),
    ]
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)
    raw = json.loads(proc.stdout.decode("utf-8"))
    vstreams = [s for s in raw.get("streams", []) if s.get("codec_type") == "video"]
    astreams = [s for s in raw.get("streams", []) if s.get("codec_type") == "audio"]
    vs = vstreams[0]
    fmt = raw.get("format", {})
    return {
        "filename": path.name,
        "size_bytes": path.stat().st_size,
        "sha256": sha256_file(path),
        "codec_name": vs.get("codec_name"),
        "profile": vs.get("profile"),
        "width": int(vs.get("width", 0)),
        "height": int(vs.get("height", 0)),
        "r_frame_rate": vs.get("r_frame_rate"),
        "avg_frame_rate": vs.get("avg_frame_rate"),
        "nb_frames": int(vs.get("nb_frames", 0)),
        "duration_s": float(vs.get("duration", fmt.get("duration", 0.0))),
        "time_base": vs.get("time_base"),
        "pix_fmt": vs.get("pix_fmt"),
        "bit_rate_bps": int(vs.get("bit_rate", fmt.get("bit_rate", 0))),
        "audio_stream_count": len(astreams),
        "faststart_moov_before_mdat": check_faststart_moov_before_mdat(path),
    }


def decode_rgb_frames(ffmpeg_bin: str, path: Path, width: int = 960, height: int = 960) -> np.ndarray:
    cmd = [
        ffmpeg_bin,
        "-v",
        "error",
        "-i",
        str(path),
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-",
    ]
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)
    arr = np.frombuffer(proc.stdout, dtype=np.uint8)
    return arr.reshape(-1, height, width, 3).copy()


def select_encoder(ffmpeg_bin: str, requested: str) -> str:
    if requested != "auto":
        return requested
    proc = subprocess.run(
        [ffmpeg_bin, "-hide_banner", "-encoders"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=True,
    )
    text = proc.stdout.decode("utf-8", errors="ignore")
    for cand in ("libx264", "h264_nvenc", "libopenh264"):
        if cand in text:
            return cand
    raise RuntimeError("No supported H.264 encoder found in ffmpeg")


def decode_yuv420p_frames(
    ffmpeg_bin: str, path: Path, width: int = 960, height: int = 960
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Decode exact native Y, U, V planes (yuv420p) so unchanged pixels have zero RGB<->YUV drift."""
    cmd = [
        ffmpeg_bin,
        "-v",
        "error",
        "-i",
        str(path),
        "-f",
        "rawvideo",
        "-pix_fmt",
        "yuv420p",
        "-",
    ]
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)
    raw = np.frombuffer(proc.stdout, dtype=np.uint8)
    y_sz = width * height
    uv_sz = (width // 2) * (height // 2)
    frame_sz = y_sz + 2 * uv_sz
    n = raw.size // frame_sz
    raw = raw.reshape(n, frame_sz)
    y_p = raw[:, :y_sz].reshape(n, height, width).copy()
    u_p = raw[:, y_sz : y_sz + uv_sz].reshape(n, height // 2, width // 2).copy()
    v_p = raw[:, y_sz + uv_sz :].reshape(n, height // 2, width // 2).copy()
    return y_p, u_p, v_p


def rgb_to_yuv420p_with_passthrough(
    rgb_frames: np.ndarray,
    orig_yuv: Tuple[np.ndarray, np.ndarray, np.ndarray],
    preserve_mask: np.ndarray,
    black_mask: np.ndarray,
) -> bytes:
    """
    Convert modified edge pixels via BT.601 limited-range RGB->YUV420p while passing
    unchanged interior pixels bit-for-bit from original YUV420p planes and setting
    pure black pixels to exact TV-range black (Y=16, U=128, V=128).
    """
    y_orig, u_orig, v_orig = orig_yuv
    n, h, w, _ = rgb_frames.shape
    chunks: List[bytes] = []
    for fi in range(n):
        f = rgb_frames[fi].astype(np.float32)
        r, g, b = f[..., 0], f[..., 1], f[..., 2]
        y_conv = np.clip(np.round(16.0 + (65.481 * r + 128.553 * g + 24.966 * b) / 255.0), 16, 235).astype(np.uint8)
        # 2x2 box average for chroma subsampling
        r2 = 0.25 * (r[0::2, 0::2] + r[0::2, 1::2] + r[1::2, 0::2] + r[1::2, 1::2])
        g2 = 0.25 * (g[0::2, 0::2] + g[0::2, 1::2] + g[1::2, 0::2] + g[1::2, 1::2])
        b2 = 0.25 * (b[0::2, 0::2] + b[0::2, 1::2] + b[1::2, 0::2] + b[1::2, 1::2])
        u_conv = np.clip(np.round(128.0 + (-37.797 * r2 - 74.203 * g2 + 112.0 * b2) / 255.0), 16, 240).astype(np.uint8)
        v_conv = np.clip(np.round(128.0 + (112.0 * r2 - 93.786 * g2 - 18.214 * b2) / 255.0), 16, 240).astype(np.uint8)

        pm = preserve_mask[fi]
        bm = black_mask[fi]
        y_out = np.where(pm, y_orig[fi], np.where(bm, np.uint8(16), y_conv))

        # 2x2 chroma masks: preserve only where all 4 luma samples are preserved; pure black where all 4 are black
        pm_uv = pm[0::2, 0::2] & pm[0::2, 1::2] & pm[1::2, 0::2] & pm[1::2, 1::2]
        bm_uv = bm[0::2, 0::2] & bm[0::2, 1::2] & bm[1::2, 0::2] & bm[1::2, 1::2]
        u_out = np.where(pm_uv, u_orig[fi], np.where(bm_uv, np.uint8(128), u_conv))
        v_out = np.where(pm_uv, v_orig[fi], np.where(bm_uv, np.uint8(128), v_conv))

        chunks.append(y_out.tobytes())
        chunks.append(u_out.tobytes())
        chunks.append(v_out.tobytes())
    return b"".join(chunks)


def encode_yuv420p_bytes(
    ffmpeg_bin: str,
    yuv_bytes: bytes,
    width: int,
    height: int,
    out_path: Path,
    fps: int = 24,
    encoder: str = "auto",
) -> str:
    enc = select_encoder(ffmpeg_bin, encoder)

    if enc == "libx264":
        enc_args = [
            "-c:v", "libx264",
            "-preset", "slow",
            "-crf", "14",
            "-profile:v", "high",
            "-level:v", "3.1",
            "-g", "48",
            "-bf", "2",
        ]
    elif enc == "h264_nvenc":
        enc_args = [
            "-c:v", "h264_nvenc",
            "-preset", "p7",
            "-tune", "hq",
            "-profile:v", "high",
            "-level", "3.1",
            "-rc", "constqp",
            "-qp", "13",
            "-g", "48",
            "-bf", "2",
        ]
    else:
        enc_args = [
            "-c:v", enc,
            "-profile:v", "high",
            "-b:v", "6M",
            "-g", "48",
        ]

    cmd = [
        ffmpeg_bin,
        "-y",
        "-v", "error",
        "-f", "rawvideo",
        "-pix_fmt", "yuv420p",
        "-s", f"{width}x{height}",
        "-r", str(fps),
        "-i", "-",
        "-an",
        *enc_args,
        "-pix_fmt", "yuv420p",
        "-r", str(fps),
        "-fps_mode", "cfr",
        "-video_track_timescale", "12288",
        "-movflags", "+faststart",
        str(out_path),
    ]
    proc = subprocess.run(cmd, input=yuv_bytes, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg encode failed ({enc}): {proc.stderr.decode('utf-8', errors='replace')}")
    return enc


def gaussian_blur_np(arr: np.ndarray, sigma: float) -> np.ndarray:
    if sigma <= 0.0:
        return arr.astype(np.float32, copy=True)
    r = max(1, int(np.ceil(3.0 * sigma)))
    x = np.arange(-r, r + 1, dtype=np.float32)
    k = np.exp(-0.5 * (x / sigma) ** 2)
    k /= k.sum()
    pad_a = ((r, r), (0, 0)) + (((0, 0),) if arr.ndim == 3 else ())
    out = np.pad(arr.astype(np.float32, copy=False), pad_a, mode="edge")
    res = np.zeros(arr.shape, dtype=np.float32)
    for i, w in enumerate(k):
        res += w * out[i : i + arr.shape[0]]
    pad_b = ((0, 0), (r, r)) + (((0, 0),) if arr.ndim == 3 else ())
    out2 = np.pad(res, pad_b, mode="edge")
    res2 = np.zeros(arr.shape, dtype=np.float32)
    for i, w in enumerate(k):
        res2 += w * out2[:, i : i + arr.shape[1]]
    return res2


def morph_dilate(mask: np.ndarray, r: int) -> np.ndarray:
    if r <= 0:
        return mask.copy()
    im = Image.fromarray((mask.astype(np.uint8) * 255), mode="L")
    return np.array(im.filter(ImageFilter.MaxFilter(2 * r + 1))) > 127


def morph_erode(mask: np.ndarray, r: int) -> np.ndarray:
    if r <= 0:
        return mask.copy()
    im = Image.fromarray((mask.astype(np.uint8) * 255), mode="L")
    return np.array(im.filter(ImageFilter.MinFilter(2 * r + 1))) > 127


def floodfill_scanline(mask: np.ndarray, seeds: np.ndarray) -> np.ndarray:
    h, w = mask.shape
    visited = np.zeros((h, w), dtype=bool)
    ys, xs = np.where(seeds & mask)
    q = deque(zip(ys.tolist(), xs.tolist()))
    while q:
        y, x = q.popleft()
        if not mask[y, x] or visited[y, x]:
            continue
        avail = mask[y] & (~visited[y])
        left_false = np.flatnonzero(~avail[:x])
        x0 = int(left_false[-1]) + 1 if len(left_false) else 0
        right_false = np.flatnonzero(~avail[x + 1 :])
        x1 = (x + int(right_false[0])) if len(right_false) else (w - 1)
        visited[y, x0 : x1 + 1] = True
        for ny in (y - 1, y + 1):
            if 0 <= ny < h:
                sub = mask[ny, x0 : x1 + 1] & (~visited[ny, x0 : x1 + 1])
                if sub.any():
                    idx = np.flatnonzero(sub)
                    starts = idx[np.concatenate(([True], np.diff(idx) > 1))]
                    for s in starts.tolist():
                        q.append((ny, x0 + s))
    return visited


def floodfill_border(bg_cand: np.ndarray, include_bottom: bool = False, y_limit: int | None = None) -> np.ndarray:
    h, w = bg_cand.shape
    seed = np.zeros((h, w), dtype=bool)
    seed[0, :] = True
    yl = h if y_limit is None else min(h, y_limit)
    seed[:yl, 0] = True
    seed[:yl, w - 1] = True
    if include_bottom:
        seed[h - 1, :] = True
    return floodfill_scanline(bg_cand, seed)


def smoothstep(e0: float | np.ndarray, e1: float | np.ndarray, x: np.ndarray) -> np.ndarray:
    t = np.clip((x - e0) / (e1 - e0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def estimate_static_background_plate(frames: np.ndarray) -> np.ndarray:
    """Reconstruct smooth static studio backdrop + empty floor RGB plate (H, W, 3)."""
    _, h, w, _ = frames.shape
    sub = frames[::3].astype(np.float32)
    y_sub = 0.299 * sub[..., 0] + 0.587 * sub[..., 1] + 0.114 * sub[..., 2]
    ch_sub = sub.max(axis=-1) - sub.min(axis=-1)
    bg_obs = (ch_sub <= 22.0) & ((sub[..., 1] - sub[..., 0]) <= 4.0) & (y_sub <= 106.0)
    bg_cnt = bg_obs.sum(axis=0)
    known_bg = bg_cnt >= 6
    denom = np.maximum(bg_cnt, 1)[..., None].astype(np.float32)
    bg_mean = (sub * bg_obs[..., None]).sum(axis=0) / denom
    dist1 = np.abs(sub - bg_mean[None]).mean(axis=-1)
    bg_obs2 = bg_obs & (dist1 <= 8.0)
    cnt2 = bg_obs2.sum(axis=0)
    bg_plate = np.where(
        (cnt2 >= 4)[..., None],
        (sub * bg_obs2[..., None]).sum(axis=0) / np.maximum(cnt2, 1)[..., None],
        bg_mean,
    ).astype(np.float32)

    for y in range(h):
        xs = np.where(known_bg[y])[0]
        if len(xs) >= 2:
            for c in range(3):
                bg_plate[y, :, c] = np.interp(np.arange(w), xs, bg_plate[y, xs, c])
        elif len(xs) == 1:
            bg_plate[y, :, :] = bg_plate[y, xs[0], :]
        elif y > 0:
            bg_plate[y] = bg_plate[y - 1]

    # Harmonic fill over occluded character core at 1/4 resolution then lock known background pixels
    bg_small = np.array(
        Image.fromarray(np.clip(bg_plate, 0, 255).astype(np.uint8)).resize((w // 4, h // 4), Image.Resampling.BILINEAR),
        dtype=np.float32,
    )
    kn_small = (
        np.array(
            Image.fromarray((known_bg.astype(np.uint8) * 255)).resize((w // 4, h // 4), Image.Resampling.NEAREST)
        )
        > 127
    )
    bg_ks = gaussian_blur_np(bg_small, 1.0)
    bg_c = bg_ks.copy()
    for _ in range(30):
        bg_c = np.where(kn_small[..., None], bg_ks, gaussian_blur_np(bg_c, 4.0))
    bg_up = np.array(
        Image.fromarray(np.clip(bg_c, 0, 255).astype(np.uint8)).resize((w, h), Image.Resampling.BICUBIC),
        dtype=np.float32,
    )
    bg_plate = np.where(known_bg[..., None], gaussian_blur_np(bg_plate, 1.5), bg_up)
    bg_plate = gaussian_blur_np(bg_plate, 1.5)
    return bg_plate


def build_control_frames(
    frames: np.ndarray,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """
    Generate:
      - frames_B: EXP-001 (pure black backdrop above floor, floor y>=855 strictly preserved)
      - frames_C: EXP-002 (strictly based on EXP-001, removes floor/shadows/reflections while protecting shoes)
      - core_masks: boolean (N, H, W) character interior core masks for lossless verification
      - preserve_b, black_b, preserve_c, black_c: exact passthrough / pure-black masks for YUV420p encoding
    """
    n, h, w, _ = frames.shape
    bg_plate = estimate_static_background_plate(frames)
    bg_chroma = bg_plate.max(axis=-1) - bg_plate.min(axis=-1)
    bg_y = 0.299 * bg_plate[..., 0] + 0.587 * bg_plate[..., 1] + 0.114 * bg_plate[..., 2]
    bg_rb = bg_plate[..., 0] - bg_plate[..., 2]
    bg_gb = bg_plate[..., 1] - bg_plate[..., 2]

    yy = np.arange(h, dtype=np.float32)[:, None]
    t_fl = np.clip((yy - 805.0) / (855.0 - 805.0), 0.0, 1.0)
    floor_keep_b = 0.5 - 0.5 * np.cos(np.pi * t_fl)

    bloom_zone = bg_y > 32.0
    bg_diff_thresh = np.where(bloom_zone, 24.0 + 1.05 * np.maximum(0.0, bg_y - 32.0), 22.0)
    bg_dch_thresh = np.where(bloom_zone, 18.0, 12.0)
    lo_t = np.where(bloom_zone, 18.0 + 0.65 * np.maximum(0.0, bg_y - 32.0), 10.0)
    hi_t = np.where(bloom_zone, 65.0 + 0.90 * np.maximum(0.0, bg_y - 32.0), 38.0)

    y0 = 800
    sub_h = h - y0
    y_abs = y0 + np.arange(sub_h)[:, None]
    fl_y_thresh = np.where(y_abs < 865, 65.0, 108.0)
    fl_b_thresh = np.where(y_abs < 865, 58.0, 92.0)
    blend_w = np.clip((np.arange(sub_h, dtype=np.float32) - 2.0) / 10.0, 0.0, 1.0)[:, None]
    w_c = np.clip((np.arange(sub_h, dtype=np.float32)) / 6.0, 0.0, 1.0)[:, None, None]
    sub_bg = bg_plate[y0:, :]

    out_b_all = np.empty_like(frames)
    out_c_all = np.empty_like(frames)
    core_masks = np.zeros((n, h, w), dtype=bool)
    preserve_b_all = np.zeros((n, h, w), dtype=bool)
    black_b_all = np.zeros((n, h, w), dtype=bool)
    preserve_c_all = np.zeros((n, h, w), dtype=bool)
    black_c_all = np.zeros((n, h, w), dtype=bool)

    for fi in range(n):
        fr = frames[fi].astype(np.float32)
        r_ch, g_ch, b_ch = fr[..., 0], fr[..., 1], fr[..., 2]
        y_luma = 0.299 * r_ch + 0.587 * g_ch + 0.114 * b_ch
        ch = fr.max(axis=-1) - fr.min(axis=-1)
        dch = np.maximum(0.0, ch - bg_chroma)
        diff = np.sqrt(((fr - bg_plate) ** 2).sum(axis=-1))
        dy = y_luma - bg_y

        # --- Stage 1: Upper character silhouette & anti-aliased matte (EXP-001) ---
        is_green = ((g_ch - b_ch) > 18.0) & ((g_ch - r_ch) > -10.0)
        is_red = ((r_ch - g_ch) > 22.0) & (r_ch > 45.0)
        is_gold_core = ((r_ch - b_ch) > (bg_rb + 30.0)) & ((g_ch - b_ch) > 18.0) & (dy > 28.0)

        bg_cand = (diff < bg_diff_thresh) & (dch < bg_dch_thresh) & (~is_green) & (~is_red) & (~is_gold_core)
        # Reject neutral studio overhead-spotlight lens bloom around hair antennae & crown
        top_bloom_bg = (
            bloom_zone
            & (yy < 280)
            & (dy < 80.0)
            & (y_luma < 168.0)
            & ((g_ch - b_ch) < 17.0)
            & ((r_ch - g_ch) < 19.0)
        )
        bg_cand = bg_cand | top_bloom_bg
        bg_cand[860:, :] = False

        bg_ext = floodfill_border(bg_cand, include_bottom=False, y_limit=860)
        fg_solid = ~bg_ext
        fg_solid[860:, :] = True

        fg_core = morph_erode(fg_solid, 1)
        ring_out = morph_dilate(fg_solid, 2) & (~fg_core)
        alpha_sil = gaussian_blur_np(fg_solid.astype(np.float32), 0.85)
        e_pix = np.maximum(smoothstep(lo_t, hi_t, diff), smoothstep(10.0, 26.0, dch))
        alpha_up = np.where(
            fg_core,
            1.0,
            np.where(ring_out, 0.55 * alpha_sil + 0.45 * np.minimum(alpha_sil * 1.4, e_pix), 0.0),
        )
        alpha_up = np.where(fg_core, 1.0, gaussian_blur_np(alpha_up, 0.6))
        alpha_up = np.where(fg_core, 1.0, alpha_up)
        alpha_up = np.where(~morph_dilate(fg_solid, 3), 0.0, alpha_up)

        # Smooth additive golden FX glow preservation in y=240..840 (no stepped cutoff!)
        in_fx_zone = (yy >= 240) & (yy < 840) & (~fg_core)
        ex_rb = (r_ch - b_ch) - bg_rb
        ex_gb = (g_ch - b_ch) - bg_gb
        glow_w = smoothstep(1.5, 18.0, ex_rb) * smoothstep(0.5, 10.0, ex_gb) * smoothstep(1.5, 16.0, dy)
        glow_w = np.where(in_fx_zone, glow_w, 0.0)
        glow_w = gaussian_blur_np(glow_w, 2.2) ** 1.15

        alpha_b = np.maximum(alpha_up, floor_keep_b)
        unmix_b = np.clip(fr - (1.0 - alpha_b[..., None]) * bg_plate, 0.0, 255.0)
        edge_scale = np.where(alpha_b >= 0.999, 1.0, smoothstep(0.02, 0.30, alpha_b))
        char_b = unmix_b * edge_scale[..., None]
        char_b = np.where(alpha_b[..., None] >= 0.999, fr, char_b)
        char_b = np.where(alpha_b[..., None] <= 0.001, 0.0, char_b)

        glow_add = np.clip(fr - bg_plate, 0.0, 255.0) * glow_w[..., None]
        out_b = np.maximum(char_b, glow_add)
        out_b = np.where(fg_core[..., None], fr, out_b)
        # Strict single-variable preservation of floor & shoe reflection (y >= 855)
        out_b[855:, :] = fr[855:, :]

        # --- Stage 2: Shoe-preserving floor & reflection removal (EXP-002, built on EXP-001) ---
        sub_fr = fr[y0:, :]
        sub_r, sub_g, sub_b = sub_fr[..., 0], sub_fr[..., 1], sub_fr[..., 2]
        sub_y = y_luma[y0:, :]

        # Protect skirt, red shoe upper, gold trim, white socks, and shaded ankles directly above shoes
        red_shoe_strong = ((sub_r - sub_g) > 25.0) & (sub_r > 62.0)
        red_shoe_dark_vivid = ((sub_r - sub_g) > 38.0) & (sub_r > 52.0)
        gold_trim = ((sub_r - sub_b) > 38.0) & (sub_y > 75.0)
        red_gold = red_shoe_strong | red_shoe_dark_vivid | gold_trim
        bright_white = (sub_y > fl_y_thresh) & (sub_b > fl_b_thresh)

        # Protect shaded sock/ankle pixels directly above red shoe columns (y=850..895)
        shoe_cols = (red_shoe_strong | red_shoe_dark_vivid)[75:123, :].any(axis=0)[None, :]
        shaded_sock = shoe_cols & (y_abs >= 850) & (y_abs <= 896) & (sub_y > 72.0) & (sub_b > 58.0) & ((sub_r - sub_b) < 28.0)

        cand_fg = (red_gold | bright_white | shaded_sock) & (y_abs <= 927)
        cand_fg[:6, :] = alpha_up[y0 : y0 + 6, :] > 0.5

        red_shoe_only = (red_shoe_strong | red_shoe_dark_vivid) & (y_abs >= 860) & (y_abs <= 923)
        white_sole_hint = (sub_y > 112.0) & (sub_b > 94.0) & (y_abs >= 905) & (y_abs <= 925)
        sole_bottom_y = np.full(w, -1, dtype=np.int32)
        sole_fill = np.zeros((sub_h, w), dtype=bool)

        for x in range(250, 710):
            rys = np.where(red_shoe_only[70:123, x])[0]
            wys = np.where(white_sole_hint[105:125, x])[0]
            if len(rys) > 0:
                ry = 70 + int(rys.max())
            elif len(wys) > 0:
                ry = 105 + int(wys.min())
            else:
                continue
            y_end_search = min(133, ry + 20)
            col_y = sub_y[ry:y_end_search, x]
            if len(col_y) < 3:
                continue
            valley_idx = None
            peak_end = min(len(col_y), 13)
            sole_peak_rel = 1 + int(np.argmax(col_y[1:peak_end])) if peak_end > 1 else 0
            sole_peak_val = col_y[sole_peak_rel]
            if sole_peak_val >= 65.0:
                search = col_y[sole_peak_rel + 1 :]
                if len(search) > 0:
                    dark_hits = np.where(search < min(62.0, 0.55 * sole_peak_val))[0]
                    if len(dark_hits) > 0:
                        valley_idx = ry + sole_peak_rel + 1 + int(dark_hits[0])
                    else:
                        m_rel = int(np.argmin(search))
                        if search[m_rel] < 80.0:
                            valley_idx = ry + sole_peak_rel + 1 + m_rel
            else:
                dark_hits = np.where(col_y[1:] < 55.0)[0]
                if len(dark_hits) > 0:
                    valley_idx = ry + 1 + int(dark_hits[0])

            if valley_idx is not None:
                valley_idx = min(valley_idx, 127)
                sole_bottom_y[x] = valley_idx
                if valley_idx > ry:
                    sole_fill[ry:valley_idx, x] = True

        valid_cols = np.where(sole_bottom_y > 0)[0]
        sb_smooth = sole_bottom_y.copy()
        for x in valid_cols:
            lo = max(250, x - 2)
            hi = min(710, x + 3)
            nb = sole_bottom_y[lo:hi]
            nb = nb[nb > 0]
            if len(nb) >= 3:
                vy = int(np.median(nb))
                sb_smooth[x] = vy
                sole_fill[vy:, x] = False

        cut_y = sb_smooth.copy()
        for x in range(250, 710):
            if cut_y[x] < 0:
                nb = sb_smooth[max(250, x - 5) : min(710, x + 6)]
                nb = nb[nb > 0]
                if len(nb) > 0:
                    cut_y[x] = int(np.min(nb))

        foot_fg = cand_fg | sole_fill
        for x in range(250, 710):
            if cut_y[x] > 0:
                foot_fg[cut_y[x] :, x] = False
        foot_fg[127:, :] = False

        seed_top = np.zeros_like(foot_fg)
        seed_top[0, :] = alpha_up[y0, :] > 0.5
        # Remove tiny isolated 1px floor bounce specks while preserving shoes/socks
        foot_closed = morph_erode(morph_dilate(foot_fg, 1), 1)
        for x in range(250, 710):
            if cut_y[x] > 0:
                foot_closed[cut_y[x] :, x] = False
        foot_closed[127:, :] = False
        foot_closed[0, :] = seed_top[0, :]

        foot_conn = floodfill_scanline(foot_closed, seed_top)
        foot_bg_ext = floodfill_border(~foot_conn, include_bottom=True)
        enclosed_holes = (~foot_conn) & (~foot_bg_ext)
        ankle_floor_gap = (
            enclosed_holes
            & (y_abs >= 850)
            & (y_abs <= 902)
            & ((sub_r - sub_g) < 18.0)
            & (sub_y < 100.0)
            & (sub_b < 88.0)
        )
        foot_solid = foot_conn | (enclosed_holes & (~ankle_floor_gap))
        foot_bg = ~foot_solid

        foot_core = morph_erode(foot_solid, 1)
        foot_alpha = gaussian_blur_np(foot_solid.astype(np.float32), 0.75)
        foot_alpha = np.where(foot_core, 1.0, foot_alpha)
        foot_alpha = np.where(morph_erode(foot_bg, 2), 0.0, foot_alpha)

        alpha_c = alpha_up.copy()
        alpha_c[y0:, :] = (1.0 - blend_w) * alpha_up[y0:, :] + blend_w * foot_alpha

        out_c = out_b.copy()
        sub_a = alpha_c[y0:, :]
        sub_unmix = np.clip(sub_fr - (1.0 - sub_a[..., None]) * sub_bg, 0.0, 255.0)
        sub_gate = smoothstep(0.05, 0.35, sub_a)
        sub_out = sub_unmix * sub_gate[..., None]
        sub_out = np.where(sub_a[..., None] >= 0.999, sub_fr, sub_out)
        sub_out = np.where(sub_a[..., None] <= 0.001, 0.0, sub_out)
        out_c[y0:, :] = (1.0 - w_c) * out_b[y0:, :] + w_c * sub_out

        out_b_u8 = np.clip(np.round(out_b), 0, 255).astype(np.uint8)
        out_c_u8 = np.clip(np.round(out_c), 0, 255).astype(np.uint8)
        out_b_all[fi] = out_b_u8
        out_c_all[fi] = out_c_u8

        # Exact passthrough & pure-black masks for zero-drift YUV420p encoding
        pres_b = fg_core.copy()
        pres_b[855:, :] = True
        preserve_b_all[fi] = pres_b
        black_b_all[fi] = (~pres_b) & (out_b_u8.max(axis=-1) == 0)

        pres_c = fg_core.copy()
        pres_c[y0:, :] = foot_core
        preserve_c_all[fi] = pres_c
        black_c_all[fi] = (~pres_c) & (out_c_u8.max(axis=-1) == 0)

        # Interior character core (eroded by 3 px inside full character silhouette)
        full_char = fg_solid.copy()
        full_char[y0:, :] = foot_solid
        core_masks[fi] = morph_erode(full_char, 3)

    return out_b_all, out_c_all, core_masks, preserve_b_all, black_b_all, preserve_c_all, black_c_all


def luma_bt601(frames: np.ndarray) -> np.ndarray:
    f = frames.astype(np.float32)
    return 0.299 * f[..., 0] + 0.587 * f[..., 1] + 0.114 * f[..., 2]


def compute_clip_roi_metrics(frames: np.ndarray) -> Dict[str, Any]:
    y_all = luma_bt601(frames)
    n = frames.shape[0]

    def roi_stats(arr: np.ndarray, include_gt15: bool = False) -> Dict[str, float]:
        flat = arr.reshape(n, -1)
        meds = np.median(flat, axis=1)
        p95s = np.percentile(flat, 95, axis=1)
        res = {
            "median_min": round(float(meds.min()), 2),
            "median_avg": round(float(meds.mean()), 2),
            "median_max": round(float(meds.max()), 2),
            "p95_avg": round(float(p95s.mean()), 2),
            "p95_max": round(float(p95s.max()), 2),
            "max": round(float(arr.max()), 2),
        }
        if include_gt15:
            gt15 = (flat > 15.0).mean(axis=1) * 100.0
            res["gt15_pct_min"] = round(float(gt15.min()), 3)
            res["gt15_pct_avg"] = round(float(gt15.mean()), 3)
            res["gt15_pct_max"] = round(float(gt15.max()), 3)
        return res

    top_beam_45 = y_all[:, 0:45, 300:660]
    top_beam_60 = y_all[:, 0:60, 300:660]
    top_corners = np.concatenate(
        [y_all[:, 0:60, 0:60].reshape(n, -1), y_all[:, 0:60, 900:960].reshape(n, -1)],
        axis=1,
    )
    bottom_corners = np.concatenate(
        [y_all[:, 900:960, 0:60].reshape(n, -1), y_all[:, 900:960, 900:960].reshape(n, -1)],
        axis=1,
    )
    all_4_corners = np.concatenate([top_corners, bottom_corners], axis=1)

    floor_refl_925 = y_all[:, 925:960, 240:720]
    floor_900 = y_all[:, 900:960, 240:720]
    shoe_side_pool = np.concatenate(
        [y_all[:, 850:925, 0:240].reshape(n, -1), y_all[:, 850:925, 720:960].reshape(n, -1)],
        axis=1,
    )

    white_jacket: Dict[str, Any] = {}
    ymean_list: List[float] = []
    ge245_list: List[float] = []
    eq255_list: List[float] = []
    for fi, (x0, y0, x1, y1) in WHITE_JACKET_ROIS.items():
        patch = frames[fi, y0:y1, x0:x1]
        yp = luma_bt601(patch)
        # Match 8.1 QC definition of cloth pixels (bright white/pink jacket pixels: Y >= 110)
        cloth = yp >= 110.0
        y_cloth = yp[cloth]
        ymean = float(y_cloth.mean()) if y_cloth.size else 0.0
        ge245 = float((y_cloth >= 245.0).mean() * 100.0) if y_cloth.size else 0.0
        eq255 = float((y_cloth >= 254.5).mean() * 100.0) if y_cloth.size else 0.0
        ymean_list.append(ymean)
        ge245_list.append(ge245)
        eq255_list.append(eq255)
        white_jacket[f"F{fi:03d}"] = {
            "roi": [x0, y0, x1, y1],
            "cloth_px": int(cloth.sum()),
            "luma_mean": round(ymean, 2),
            "luma_p95": round(float(np.percentile(y_cloth, 95)), 2) if y_cloth.size else 0.0,
            "cloth_ge245_pct": round(ge245, 3),
            "cloth_eq255_pct": round(eq255, 3),
        }

    return {
        "top_beam_y0_45_x300_660": roi_stats(top_beam_45),
        "top_beam_y0_60_x300_660": roi_stats(top_beam_60),
        "corners_top_2": roi_stats(top_corners),
        "corners_bottom_2": roi_stats(bottom_corners),
        "corners_all_4": roi_stats(all_4_corners),
        "floor_reflection_y925_960_x240_720": roi_stats(floor_refl_925, include_gt15=True),
        "floor_under_feet_y900_960_x240_720": roi_stats(floor_900, include_gt15=True),
        "shoe_side_light_pool_y850_925": roi_stats(shoe_side_pool, include_gt15=True),
        "white_jacket_summary": {
            "luma_mean_min": round(min(ymean_list), 2),
            "luma_mean_avg": round(float(np.mean(ymean_list)), 2),
            "luma_mean_max": round(max(ymean_list), 2),
            "ge245_pct_avg": round(float(np.mean(ge245_list)), 3),
            "ge245_pct_max": round(max(ge245_list), 3),
            "eq255_pct_max": round(max(eq255_list), 3),
        },
        "white_jacket_by_frame": white_jacket,
    }


def compute_core_fidelity(ref: np.ndarray, cand: np.ndarray, core_masks: np.ndarray) -> Dict[str, float]:
    diff = np.abs(ref.astype(np.float32) - cand.astype(np.float32))
    # Character core across all 121 frames
    m3 = np.broadcast_to(core_masks[..., None], diff.shape)
    core_diff = diff[m3]
    mse = float(np.mean(core_diff ** 2))
    mad = float(np.mean(core_diff))
    p99 = float(np.percentile(core_diff, 99))
    psnr = float(10.0 * np.log10((255.0 ** 2) / mse)) if mse > 1e-12 else 99.99

    # Upper region y < 800 full-frame diff (to verify B vs C single-variable isolation)
    upper_diff = diff[:, :800, :, :]
    upper_mad = float(np.mean(upper_diff))
    upper_mse = float(np.mean(upper_diff ** 2))
    upper_psnr = float(10.0 * np.log10((255.0 ** 2) / upper_mse)) if upper_mse > 1e-12 else 99.99

    # Floor reflection region y=925..960, x=240..720 diff (to verify A vs B preserves floor!)
    floor_diff = diff[:, 925:960, 240:720, :]
    floor_mad = float(np.mean(floor_diff))

    return {
        "char_core_psnr_db": round(psnr, 2),
        "char_core_mad": round(mad, 3),
        "char_core_p99_abs_diff": round(p99, 2),
        "upper_y0_800_mad": round(upper_mad, 3),
        "upper_y0_800_psnr_db": round(upper_psnr, 2),
        "floor_y925_960_mad": round(floor_mad, 3),
    }


def generate_verification_pngs(
    verify_dir: Path,
    frames_a: np.ndarray,
    frames_b: np.ndarray,
    frames_c: np.ndarray,
) -> List[str]:
    verify_dir.mkdir(parents=True, exist_ok=True)
    generated: List[str] = []

    # 1. compare_triplets_keyframes.png (6 keyframes: F000/F024/F040/F060/F084/F120, 3 columns A | B | C)
    cell = 480
    hdr = 34
    canvas = Image.new("RGB", (cell * 3 + 8, (cell + hdr) * len(KEYFRAMES)), (18, 18, 22))
    dr = ImageDraw.Draw(canvas)
    col_titles = [
        "Original A (Source Reference)",
        "EXP-001 B (Black BG, Floor Preserved)",
        "EXP-002 C (Black BG + Floor/Refl Removed)",
    ]
    col_colors = [(255, 220, 90), (90, 230, 255), (110, 255, 140)]
    for row_i, fi in enumerate(KEYFRAMES):
        y_top = row_i * (cell + hdr)
        for col_i, arr in enumerate((frames_a, frames_b, frames_c)):
            x_left = col_i * (cell + 4)
            im = Image.fromarray(arr[fi]).resize((cell, cell), Image.Resampling.LANCZOS)
            canvas.paste(im, (x_left, y_top + hdr))
            label = f"F{fi:03d} ({fi/24.0:.2f}s) | {col_titles[col_i]}"
            dr.text((x_left + 10, y_top + 9), label, fill=col_colors[col_i])
    p1 = verify_dir / "compare_triplets_keyframes.png"
    canvas.save(p1)
    generated.append(p1.name)

    # 2. zoom_hair_and_sleeves_edge.png (3x magnification of antennae/hair & white fur sleeve edges, A | B | C)
    # 4 representative rows: F000 Antennae, F040 Antennae+Bun, F000 White Fur Sleeve, F084/F090 White Fur Sleeve+Hand
    specs_hs = [
        (0, (360, 45, 600, 165), "F000 Hair Antennae (3x)"),
        (40, (350, 45, 590, 165), "F040 Turned Hair Antennae & Bun (3x)"),
        (0, (235, 390, 475, 510), "F000 Left White Fur Sleeve & Hair (3x)"),
        (84, (280, 405, 520, 525), "F084 White Fur Sleeve & Hand (3x)"),
    ]
    zw, zh = 240 * 3, 120 * 3
    hdr2 = 30
    img_hs = Image.new("RGB", (zw * 3 + 8, (zh + hdr2) * len(specs_hs)), (18, 18, 22))
    dr2 = ImageDraw.Draw(img_hs)
    for r_i, (fi, (x0, y0, x1, y1), title) in enumerate(specs_hs):
        yt = r_i * (zh + hdr2)
        for c_i, (arr, tag, col) in enumerate(
            ((frames_a, "Orig A", (255, 220, 90)), (frames_b, "EXP-001 B", (90, 230, 255)), (frames_c, "EXP-002 C", (110, 255, 140)))
        ):
            xl = c_i * (zw + 4)
            crop = Image.fromarray(arr[fi, y0:y1, x0:x1]).resize((zw, zh), Image.Resampling.NEAREST)
            img_hs.paste(crop, (xl, yt + hdr2))
            dr2.text((xl + 10, yt + 8), f"{title} | {tag}", fill=col)
    p2 = verify_dir / "zoom_hair_and_sleeves_edge.png"
    img_hs.save(p2)
    generated.append(p2.name)

    # 3. zoom_shoes_and_floor_edge.png (3x magnification of red shoes + white soles + floor reflection, A | B | C)
    shoe_frames = [
        (0, (330, 845, 610, 960), "F000 Front Standing Shoes (3x)"),
        (24, (330, 845, 610, 960), "F024 Weight Shift Shoes (3x)"),
        (40, (270, 845, 610, 960), "F040 Lifted Left Toe + Standing Right Shoe (3x)"),
        (60, (270, 845, 610, 960), "F060 Hold Pose Lifted Toe + Right Shoe (3x)"),
        (84, (330, 845, 610, 960), "F084 Return Standing Shoes (3x)"),
        (120, (330, 845, 610, 960), "F120 Loop End Shoes (3x)"),
    ]
    # Normalize crop width to 340px -> 3x = 1020px wide, height 115px -> 3x = 345px
    sw, sh = 340 * 3, 115 * 3
    img_sh = Image.new("RGB", (sw * 3 + 8, (sh + hdr2) * len(shoe_frames)), (18, 18, 22))
    dr3 = ImageDraw.Draw(img_sh)
    for r_i, (fi, (x0, y0, x1, y1), title) in enumerate(shoe_frames):
        # Center crop to 340px width
        cx = (x0 + x1) // 2
        cx0 = max(0, cx - 170)
        cx1 = cx0 + 340
        yt = r_i * (sh + hdr2)
        for c_i, (arr, tag, col) in enumerate(
            ((frames_a, "Orig A", (255, 220, 90)), (frames_b, "EXP-001 B (Floor Kept)", (90, 230, 255)), (frames_c, "EXP-002 C (Refl Removed)", (110, 255, 140)))
        ):
            xl = c_i * (sw + 4)
            crop = Image.fromarray(arr[fi, y0:y1, cx0:cx1]).resize((sw, sh), Image.Resampling.NEAREST)
            img_sh.paste(crop, (xl, yt + hdr2))
            dr3.text((xl + 10, yt + 8), f"{title} | {tag}", fill=col)
    p3 = verify_dir / "zoom_shoes_and_floor_edge.png"
    img_sh.save(p3)
    generated.append(p3.name)

    # 4. diff_heatmap_A_B_C.png (|A-B| and |B-C| amplified difference heatmaps across 4 keyframes)
    hm_frames = [0, 40, 60, 120]
    fig, axes = plt.subplots(len(hm_frames), 3, figsize=(15, 18), dpi=130)
    fig.patch.set_facecolor("#111318")
    for r_i, fi in enumerate(hm_frames):
        da_b = np.abs(frames_a[fi].astype(np.float32) - frames_b[fi].astype(np.float32)).mean(axis=-1)
        db_c = np.abs(frames_b[fi].astype(np.float32) - frames_c[fi].astype(np.float32)).mean(axis=-1)

        axes[r_i, 0].imshow(frames_a[fi])
        axes[r_i, 0].set_title(f"F{fi:03d} Source A", color="white", fontsize=11)
        axes[r_i, 0].axis("off")

        im1 = axes[r_i, 1].imshow(da_b, cmap="inferno", vmin=0, vmax=60)
        axes[r_i, 1].set_title(
            f"F{fi:03d} |A - B| (Stage 1: Top Beam & BG Only)\nTopBeam mean={da_b[0:45,300:660].mean():.1f}, Floor925 mean={da_b[925:960,240:720].mean():.2f}",
            color="#66e8ff",
            fontsize=10,
        )
        axes[r_i, 1].axis("off")

        im2 = axes[r_i, 2].imshow(db_c, cmap="inferno", vmin=0, vmax=60)
        axes[r_i, 2].set_title(
            f"F{fi:03d} |B - C| (Stage 2: Floor & Refl Only)\nUpper(y<800) mean={db_c[:800,:].mean():.2f}, Floor925 mean={db_c[925:960,240:720].mean():.1f}",
            color="#7aff9b",
            fontsize=10,
        )
        axes[r_i, 2].axis("off")

    cbar_ax = fig.add_axes([0.92, 0.15, 0.018, 0.7])
    cb = fig.colorbar(im1, cax=cbar_ax)
    cb.set_label("Mean |RGB Difference| (0..60+ levels)", color="white", fontsize=11)
    cb.ax.yaxis.set_tick_params(color="white")
    plt.setp(plt.getp(cb.ax.axes, "yticklabels"), color="white")
    fig.suptitle(
        "Single-Variable Difference Heatmaps: |A - B| (EXP-001) vs |B - C| (EXP-002)\n"
        "Zero character-interior leakage; Stage 1 alters only backdrop above floor, Stage 2 alters only floor & shoe reflections",
        color="white",
        fontsize=13,
        y=0.992,
    )
    plt.subplots_adjust(left=0.02, right=0.90, top=0.935, bottom=0.02, wspace=0.06, hspace=0.18)
    p4 = verify_dir / "diff_heatmap_A_B_C.png"
    fig.savefig(p4, facecolor=fig.get_facecolor())
    plt.close(fig)
    generated.append(p4.name)

    return generated


def main() -> int:
    parser = argparse.ArgumentParser(description="Build EXP-001 and EXP-002 offline control MP4s.")
    parser.add_argument("--input", required=True, help="Path to source archived MP4 (read-only).")
    parser.add_argument("--out-dir", default=".", help="Output clips directory (default: current directory).")
    parser.add_argument("--ffmpeg", default="ffmpeg", help="Path to ffmpeg executable.")
    parser.add_argument("--ffprobe", default="ffprobe", help="Path to ffprobe executable.")
    parser.add_argument("--encoder", default="auto", help="H.264 encoder: auto, libx264, h264_nvenc, libopenh264.")
    parser.add_argument("--skip-verify", action="store_true", help="Skip generating verification PNGs and metrics.")
    args = parser.parse_args()

    t_start = time.time()
    src_path = Path(args.input).resolve()
    out_dir = Path(args.out_dir).resolve()
    verify_dir = out_dir / "verify"
    out_dir.mkdir(parents=True, exist_ok=True)

    ffmpeg_bin = args.ffmpeg if Path(args.ffmpeg).exists() else (shutil.which(args.ffmpeg) or args.ffmpeg)
    ffprobe_bin = args.ffprobe if Path(args.ffprobe).exists() else (shutil.which(args.ffprobe) or args.ffprobe)

    print("[1/5] Probing & decoding source MP4 (RGB24 + native YUV420p passthrough planes)...")
    probe_a = probe_video(ffprobe_bin, src_path)
    frames_a = decode_rgb_frames(ffmpeg_bin, src_path, probe_a["width"], probe_a["height"])
    orig_yuv = decode_yuv420p_frames(ffmpeg_bin, src_path, probe_a["width"], probe_a["height"])
    assert frames_a.shape == (121, 960, 960, 3), f"Unexpected shape: {frames_a.shape}"

    print("[2/5] Computing EXP-001 (B) & EXP-002 (C) single-variable mattes across 121 frames...")
    t_proc = time.time()
    frames_b_pre, frames_c_pre, core_masks, pres_b, blk_b, pres_c, blk_c = build_control_frames(frames_a)
    print(f"      Processed 121 frames in {time.time() - t_proc:.2f}s")

    out_b_path = out_dir / "EXP-001-black-bg.mp4"
    out_c_path = out_dir / "EXP-002-black-bg-no-reflection.mp4"

    print("[3/5] Encoding EXP-001 & EXP-002 MP4s via zero-drift YUV420p passthrough (H.264 High / 960x960 / 24fps CFR / faststart)...")
    yuv_b = rgb_to_yuv420p_with_passthrough(frames_b_pre, orig_yuv, pres_b, blk_b)
    yuv_c = rgb_to_yuv420p_with_passthrough(frames_c_pre, orig_yuv, pres_c, blk_c)
    enc_b = encode_yuv420p_bytes(ffmpeg_bin, yuv_b, 960, 960, out_b_path, fps=24, encoder=args.encoder)
    enc_c = encode_yuv420p_bytes(ffmpeg_bin, yuv_c, 960, 960, out_c_path, fps=24, encoder=args.encoder)
    print(f"      Encoded with {enc_b} / {enc_c}")

    if args.skip_verify:
        print(f"Done in {time.time() - t_start:.2f}s (verify skipped).")
        return 0

    print("[4/5] Re-decoding final encoded MP4s for post-encode quantitative verification...")
    probe_b = probe_video(ffprobe_bin, out_b_path)
    probe_c = probe_video(ffprobe_bin, out_c_path)
    frames_b = decode_rgb_frames(ffmpeg_bin, out_b_path, 960, 960)
    frames_c = decode_rgb_frames(ffmpeg_bin, out_c_path, 960, 960)

    metrics_a = compute_clip_roi_metrics(frames_a)
    metrics_b = compute_clip_roi_metrics(frames_b)
    metrics_c = compute_clip_roi_metrics(frames_c)

    fidelity = {
        "A_vs_B_post_encode": compute_core_fidelity(frames_a, frames_b, core_masks),
        "A_vs_C_post_encode": compute_core_fidelity(frames_a, frames_c, core_masks),
        "B_vs_C_post_encode": compute_core_fidelity(frames_b, frames_c, core_masks),
        "A_vs_B_pre_encode": compute_core_fidelity(frames_a, frames_b_pre, core_masks),
        "B_vs_C_pre_encode": compute_core_fidelity(frames_b_pre, frames_c_pre, core_masks),
    }

    print("[5/5] Generating 4 verification PNGs and control-clips-metrics.json...")
    png_names = generate_verification_pngs(verify_dir, frames_a, frames_b, frames_c)

    summary = {
        "task_id": "HP81-CONTROLS-PREP-21",
        "encoder_used": enc_b,
        "retention_policy": {
            "scope": "local_internal_device_blind_test_only",
            "retain_until": "2027-01-18",
            "deletion_requires": "ALOK_explicit_approval",
            "external_share_upload_commercial": "PROHIBITED",
        },
        "ffprobe_specs": {
            "A_original": probe_a,
            "B_EXP_001_black_bg": probe_b,
            "C_EXP_002_black_bg_no_reflection": probe_c,
        },
        "roi_metrics": {
            "A_original": metrics_a,
            "B_EXP_001_black_bg": metrics_b,
            "C_EXP_002_black_bg_no_reflection": metrics_c,
        },
        "fidelity_and_single_variable_isolation": fidelity,
        "verification_images": [f"verify/{name}" for name in png_names],
    }

    metrics_path = out_dir / "control-clips-metrics.json"
    metrics_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"ALL DONE in {time.time() - t_start:.2f}s!")
    print(f"  B: {out_b_path.name} ({probe_b['size_bytes']} bytes, sha256={probe_b['sha256']})")
    print(f"  C: {out_c_path.name} ({probe_c['size_bytes']} bytes, sha256={probe_c['sha256']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
