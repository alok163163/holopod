#!/usr/bin/env python3
"""
Offline deterministic generator for HoloPod 8.1 EXP-004 graded selective
white-garment highlight-compression control clips, built strictly on Clip C
(EXP-002-black-bg-no-reflection.mp4):
  - EXP-004-C1-jacket-y130.mp4 : gentle highlight compression (jacket Ymean ~130, p95 <= 165)
  - EXP-004-C2-jacket-y105.mp4 : primary POV LED target (jacket Ymean ~105, p95 <= 135)
  - EXP-004-C3-jacket-y085.mp4 : lower-bound probe (jacket Ymean ~84, p95 <= 108)

Algorithm highlights:
  1. Pure-black background lock: every C0 pixel with max(R,G,B) <= 2 stays exact
     RGB(0,0,0) and TV-range YUV(16,128,128), preventing POV LED low-gray blue haze.
  2. Smooth, temporally continuous selective white/pale-pink garment compression:
     protects saturated orange-red skirt, gold koi/clasps, turquoise jade button,
     red ribbons/shoes, and yellow-green hair via smooth saturation & chroma gates
     plus native YUV420p passthrough on unmodified pixels.
  3. Separate gentle face/cheek highlight knee that eases jaw/cheek bloom while
     explicitly protecting dark eye outlines, amber iris, pink blush, and crisp
     white specular eye catchlights.
  4. Foreground-normalized local micro-contrast inside the jacket interior (zero
     silhouette halo) plus gentle warm-pink chroma retention and warm-white guard
     so dimmed white cloth stays crisp and natural on circular POV LED hardware.

Pure offline stdlib + numpy + Pillow + matplotlib + local ffmpeg/ffprobe.
No network access, no external APIs, no hardcoded private paths.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageFilter


# Exact white-jacket ROIs matching 8.1 first-order QC & build_controls.py
WHITE_JACKET_ROIS: Dict[int, Tuple[int, int, int, int]] = {
    0: (390, 390, 560, 535),
    36: (420, 385, 650, 520),
    48: (410, 385, 660, 525),
    60: (415, 385, 655, 525),
    84: (395, 390, 570, 535),
    120: (390, 390, 560, 535),
}

# Face/cheek ROIs covering face, eyes, cheeks, jaw across reference keyframes
FACE_CHEEK_ROIS: Dict[int, Tuple[int, int, int, int]] = {
    0: (400, 235, 555, 345),
    36: (440, 230, 585, 345),
    48: (435, 230, 585, 345),
    60: (425, 225, 575, 340),
    84: (405, 235, 560, 345),
    120: (400, 235, 555, 345),
}

# Orange-red pleated skirt ROIs across reference keyframes
RED_SKIRT_ROIS: Dict[int, Tuple[int, int, int, int]] = {
    0: (340, 575, 620, 830),
    36: (340, 585, 675, 830),
    48: (340, 585, 685, 830),
    60: (340, 585, 660, 830),
    84: (360, 575, 610, 830),
    120: (340, 575, 620, 830),
}

REF_KEYFRAMES: List[int] = [0, 36, 48, 60, 84, 120]
COMPARE_KEYFRAMES: List[int] = [0, 36, 60, 120]

EXPECTED_C0_SIZE = 5565416
EXPECTED_C0_SHA256 = "5ed7ced17766e755129634244bc13cccd6dce74953e5dc77f44d6a8218891df5"


@dataclass(frozen=True)
class TierConfig:
    tier_id: str
    filename: str
    label: str
    # Smooth soft-knee tone curve for white/pale-pink jacket pixels:
    # Y_comp = y_anchor + (y_ceil - y_anchor) * ((1 + knee_k) * u^gamma) / (1 + knee_k * u^gamma)
    y_anchor: float
    y_ceil: float
    knee_k: float
    gamma: float
    # Local foreground-normalized micro-contrast boost inside dimmed jacket interior
    detail_gain: float
    # Subtle chroma retention inside dimmed jacket to preserve light-pink peony embroidery
    jacket_chroma_boost: float
    # Luma-neutral warm-white guard (R/G vs B) to avoid POV LED low-gray blue-violet shift
    warm_r: float
    warm_g: float
    warm_b: float
    # Separate gentle face/cheek highlight attenuation (protects eyes, catchlights, blush)
    face_atten: float
    face_blush_keep: float
    # Target acceptance bounds
    target_jacket_ymean_lo: float
    target_jacket_ymean_hi: float
    target_jacket_p95_max: float
    target_face_hi_drop_lo: float
    target_face_hi_drop_hi: float


TIERS: List[TierConfig] = [
    TierConfig(
        tier_id="C1",
        filename="EXP-004-C1-jacket-y130.mp4",
        label="EXP-004 C1 (Jacket ~Y130)",
        y_anchor=38.0,
        y_ceil=164.0,
        knee_k=0.85,
        gamma=1.00,
        detail_gain=0.22,
        jacket_chroma_boost=0.10,
        warm_r=0.004,
        warm_g=0.001,
        warm_b=-0.015,
        face_atten=0.130,
        face_blush_keep=0.08,
        target_jacket_ymean_lo=126.0,
        target_jacket_ymean_hi=134.0,
        target_jacket_p95_max=165.0,
        target_face_hi_drop_lo=8.0,
        target_face_hi_drop_hi=14.0,
    ),
    TierConfig(
        tier_id="C2",
        filename="EXP-004-C2-jacket-y105.mp4",
        label="EXP-004 C2 (Jacket ~Y105 Primary)",
        y_anchor=32.0,
        y_ceil=125.0,
        knee_k=1.15,
        gamma=1.00,
        detail_gain=0.28,
        jacket_chroma_boost=0.16,
        warm_r=0.006,
        warm_g=0.002,
        warm_b=-0.024,
        face_atten=0.200,
        face_blush_keep=0.11,
        target_jacket_ymean_lo=101.0,
        target_jacket_ymean_hi=109.0,
        target_jacket_p95_max=135.0,
        target_face_hi_drop_lo=14.0,
        target_face_hi_drop_hi=20.0,
    ),
    TierConfig(
        tier_id="C3",
        filename="EXP-004-C3-jacket-y085.mp4",
        label="EXP-004 C3 (Jacket ~Y085 Probe)",
        y_anchor=24.0,
        y_ceil=98.0,
        knee_k=1.40,
        gamma=1.00,
        detail_gain=0.30,
        jacket_chroma_boost=0.20,
        warm_r=0.008,
        warm_g=0.002,
        warm_b=-0.032,
        face_atten=0.245,
        face_blush_keep=0.14,
        target_jacket_ymean_lo=80.0,
        target_jacket_ymean_hi=88.0,
        target_jacket_p95_max=108.0,
        target_face_hi_drop_lo=18.0,
        target_face_hi_drop_hi=24.0,
    ),
]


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


def decode_yuv420p_frames(
    ffmpeg_bin: str, path: Path, width: int = 960, height: int = 960
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Decode native Y, U, V planes (yuv420p) for zero-drift passthrough of protected pixels."""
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


def rgb_to_yuv420p_with_passthrough(
    rgb_frames: np.ndarray,
    orig_yuv: Tuple[np.ndarray, np.ndarray, np.ndarray],
    preserve_mask: np.ndarray,
    black_mask: np.ndarray,
) -> bytes:
    """
    Convert modified pixels via BT.601 limited-range RGB->YUV420p while passing
    protected untouched pixels bit-for-bit from C0's YUV420p planes and locking
    pure-black background pixels to exact TV-range black (Y=16, U=128, V=128).
    """
    y_orig, u_orig, v_orig = orig_yuv
    n = rgb_frames.shape[0]
    chunks: List[bytes] = []
    for fi in range(n):
        f = rgb_frames[fi].astype(np.float32)
        r, g, b = f[..., 0], f[..., 1], f[..., 2]
        y_conv = np.clip(
            np.round(16.0 + (65.481 * r + 128.553 * g + 24.966 * b) / 255.0),
            16,
            235,
        ).astype(np.uint8)
        r2 = 0.25 * (r[0::2, 0::2] + r[0::2, 1::2] + r[1::2, 0::2] + r[1::2, 1::2])
        g2 = 0.25 * (g[0::2, 0::2] + g[0::2, 1::2] + g[1::2, 0::2] + g[1::2, 1::2])
        b2 = 0.25 * (b[0::2, 0::2] + b[0::2, 1::2] + b[1::2, 0::2] + b[1::2, 1::2])
        u_conv = np.clip(
            np.round(128.0 + (-37.797 * r2 - 74.203 * g2 + 112.0 * b2) / 255.0),
            16,
            240,
        ).astype(np.uint8)
        v_conv = np.clip(
            np.round(128.0 + (112.0 * r2 - 93.786 * g2 - 18.214 * b2) / 255.0),
            16,
            240,
        ).astype(np.uint8)

        pm = preserve_mask[fi]
        bm = black_mask[fi]
        y_out = np.where(bm, np.uint8(16), np.where(pm, y_orig[fi], y_conv))

        pm_uv = pm[0::2, 0::2] & pm[0::2, 1::2] & pm[1::2, 0::2] & pm[1::2, 1::2]
        bm_uv = bm[0::2, 0::2] & bm[0::2, 1::2] & bm[1::2, 0::2] & bm[1::2, 1::2]
        u_out = np.where(bm_uv, np.uint8(128), np.where(pm_uv, u_orig[fi], u_conv))
        v_out = np.where(bm_uv, np.uint8(128), np.where(pm_uv, v_orig[fi], v_conv))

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
            "-crf", "15",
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
            "-level:v", "3.1",
            "-rc", "constqp",
            "-qp", "13",
            "-g", "48",
            "-bf", "2",
        ]
    else:
        enc_args = [
            "-c:v", enc,
            "-profile:v", "high",
            "-b:v", "8M",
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


def smoothstep(e0: float, e1: float, x: np.ndarray) -> np.ndarray:
    t = np.clip((x - e0) / (e1 - e0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def gaussian_blur_2d(arr: np.ndarray, sigma: float, lo: float = 0.0, hi: float = 1.0) -> np.ndarray:
    """Fast C-accelerated Pillow Gaussian blur on scaled 8-bit buffers."""
    if sigma <= 0.0:
        return arr.astype(np.float32, copy=True)
    scale = 255.0 / (hi - lo)
    u8 = np.clip(np.round((arr - lo) * scale), 0.0, 255.0).astype(np.uint8)
    out = np.array(
        Image.fromarray(u8, mode="L").filter(ImageFilter.GaussianBlur(radius=float(sigma))),
        dtype=np.float32,
    )
    return out * ((hi - lo) / 255.0) + lo


def morph_erode_bool(mask: np.ndarray, r: int) -> np.ndarray:
    if r <= 0:
        return mask.copy()
    im = Image.fromarray((mask.astype(np.uint8) * 255), mode="L")
    return np.array(im.filter(ImageFilter.MinFilter(2 * r + 1))) > 127


def min_filter_u8(arr_u8: np.ndarray, size: int) -> np.ndarray:
    im = Image.fromarray(arr_u8, mode="L")
    return np.array(im.filter(ImageFilter.MinFilter(size)), dtype=np.float32)


def luma_bt601(frames: np.ndarray) -> np.ndarray:
    f = frames.astype(np.float32)
    return 0.299 * f[..., 0] + 0.587 * f[..., 1] + 0.114 * f[..., 2]


def build_spatial_priors(h: int = 960, w: int = 960) -> Dict[str, np.ndarray]:
    """Build smooth, seam-free 2D spatial priors for head/face, eye band, and garment."""
    yy = np.arange(h, dtype=np.float32)[:, None]
    xx = np.arange(w, dtype=np.float32)[None, :]

    # Head/face smooth envelope (covers front & 3/4 turned poses, avoids raised right sleeve x > 595)
    head_y = smoothstep(185.0, 215.0, yy) * (1.0 - smoothstep(340.0, 372.0, yy))
    head_x = smoothstep(355.0, 392.0, xx) * (1.0 - smoothstep(582.0, 622.0, xx))
    sp_head = (head_y * head_x).astype(np.float32)

    # Eye band inside head for explicit crisp specular catchlight protection
    eye_y = smoothstep(215.0, 232.0, yy) * (1.0 - smoothstep(308.0, 326.0, yy))
    eye_x = smoothstep(375.0, 400.0, xx) * (1.0 - smoothstep(565.0, 592.0, xx))
    sp_eye_band = (eye_y * eye_x).astype(np.float32)

    # Jacket + sleeves spatial envelope:
    # - Main torso & lowered sleeves: y ~ 345..555
    # - Raised right sleeve during gesture (F036..F065): extends up to y ~ 275 on x > 560
    torso_y = smoothstep(338.0, 368.0, yy) * (1.0 - smoothstep(538.0, 578.0, yy))
    raised_arm_x = smoothstep(555.0, 600.0, xx)
    raised_arm_y = smoothstep(265.0, 300.0, yy) * (1.0 - smoothstep(535.0, 575.0, yy))
    sp_torso_sleeves = np.maximum(torso_y, raised_arm_x * raised_arm_y)
    # Smoothly yield inside central head oval so chin/cheeks use the dedicated face knee
    sp_torso_sleeves = sp_torso_sleeves * (1.0 - 0.92 * sp_head)

    # White socks & white shoe soles band (gently included so socks don't blow out on LED fan;
    # saturated red shoes are strictly protected by color/saturation gates)
    sp_socks = 0.72 * smoothstep(825.0, 850.0, yy) * (1.0 - smoothstep(922.0, 938.0, yy))

    sp_garment = np.clip(np.maximum(sp_torso_sleeves, sp_socks), 0.0, 1.0).astype(np.float32)

    return {
        "sp_head": sp_head,
        "sp_eye_band": sp_eye_band,
        "sp_garment": sp_garment,
    }


def precompute_frame_features(
    frames_c0: np.ndarray,
    priors: Dict[str, np.ndarray],
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """
    Precompute temporally stable, smooth per-frame maps from C0 once for all 3 tiers:
      - bg_black      : (N, H, W) bool   exact pure-black lock mask (max(R,G,B) <= 2)
      - w_jacket_all  : (N, H, W) float32 selective white/pale-pink garment weight [0..1]
      - w_face_all    : (N, H, W) float32 selective face/cheek highlight weight [0..1]
      - detail_all    : (N, H, W) float32 foreground-normalized local luma detail (zero edge halo)
      - interior_all  : (N, H, W) float32 feathered foreground interior weight [0..1]
    """
    n, h, w, _ = frames_c0.shape
    sp_head = priors["sp_head"]
    sp_eye_band = priors["sp_eye_band"]
    sp_garment = priors["sp_garment"]

    bg_black = np.empty((n, h, w), dtype=bool)
    w_jacket_all = np.empty((n, h, w), dtype=np.float32)
    w_face_all = np.empty((n, h, w), dtype=np.float32)
    detail_all = np.empty((n, h, w), dtype=np.float32)
    interior_all = np.empty((n, h, w), dtype=np.float32)

    for fi in range(n):
        fr_u8 = frames_c0[fi]
        blk = fr_u8.max(axis=-1) <= 2
        bg_black[fi] = blk
        fg_f = (~blk).astype(np.float32)

        fr = fr_u8.astype(np.float32)
        r, g, b = fr[..., 0], fr[..., 1], fr[..., 2]
        y = 0.299 * r + 0.587 * g + 0.114 * b
        mx = fr.max(axis=-1)
        mn = fr.min(axis=-1)
        s = (mx - mn) / (mx + 1e-6)
        rg = r - g
        gb = g - b
        rb = r - b

        # --- 1. Selective white / light-pink garment weight ---
        # Include pale-pink peony embroidery AND its deeper rosy-pink center (G-B <= 14, S <= 0.56)
        # smoothly WITH the jacket so peonies compress naturally with fabric folds and never glow
        # brighter than dimmed cloth, while strictly protecting vivid orange-red skirt/collar/cuffs
        # (S ~ 0.70..0.92, R-G ~ 90..130, G-B ~ 22..40), yellow-green hair, gold clasps/FX,
        # turquoise jade button, and red ribbons/shoes.
        g_sat = 1.0 - smoothstep(0.54, 0.70, s)
        # Strictly exclude turquoise jade button & yellow-green hair (G > R with chroma)
        g_not_green_turq = 1.0 - smoothstep(-2.0, 9.0, g - r) * smoothstep(0.14, 0.26, s)
        # Exclude golden FX ribbon (including its 2px white-hot center via blurred golden halo),
        # gold frog clasps, and peachy hands/skin
        den4 = np.maximum(gaussian_blur_2d(fg_f, 4.0, 0.0, 1.0), 1e-3)
        gb_aura = gaussian_blur_2d(np.clip(gb, 0.0, 120.0) * fg_f, 4.0, 0.0, 120.0) / den4
        rb_aura = gaussian_blur_2d(np.clip(rb, 0.0, 180.0) * fg_f, 4.0, 0.0, 180.0) / den4
        g_not_warm_gold = (
            (1.0 - smoothstep(18.0, 32.0, gb) * smoothstep(58.0, 88.0, rb))
            * (1.0 - smoothstep(22.0, 36.0, gb_aura) * smoothstep(62.0, 92.0, rb_aura))
        )
        # Extra guard against vivid orange-red collar/cuff lining & red skirt (warm orange-red G-B >= 14),
        # without falsely excluding cool rosy-pink peony petal centers (G-B <= 12)
        g_not_red = 1.0 - smoothstep(76.0, 102.0, rg) * smoothstep(12.0, 24.0, gb)
        # Preserve deep crease shadows inside folds (compress mid-highs & highlights smoothly)
        g_luma = smoothstep(48.0, 110.0, y)

        w_j_raw = sp_garment * g_sat * g_not_green_turq * g_not_warm_gold * g_not_red * g_luma * fg_f
        # Gentle spatial feather (sigma=1.3) so embroidery/button/collar transitions have zero seams
        w_j = gaussian_blur_2d(w_j_raw, 1.3, 0.0, 1.0) * fg_f
        # Re-apply hard protection against high-sat orange-red/green/turquoise bleeding into adjacent cloth
        hard_prot = np.maximum(
            smoothstep(0.64, 0.78, s),
            smoothstep(6.0, 18.0, g - r) * smoothstep(0.20, 0.34, s),
        )
        w_j = np.clip(w_j * (1.0 - hard_prot), 0.0, 1.0)

        # --- 2. Separate gentle face/cheek highlight knee (sparing eyes, iris, catchlights) ---
        y_u8 = np.clip(np.round(y), 0, 255).astype(np.uint8)
        y_min9 = min_filter_u8(y_u8, 9)
        y_blur4 = gaussian_blur_2d(y, 4.0, 0.0, 255.0)

        # Detect ONLY crisp tiny white specular eye catchlights adjacent to dark iris/lashes
        # (requiring both dark neighbor AND local positive luma spike + low saturation avoids
        # false positives on smooth turned cheeks adjacent to dark hair/background)
        catch_raw = (
            sp_eye_band
            * smoothstep(160.0, 192.0, y)
            * (1.0 - smoothstep(80.0, 120.0, y_min9))
            * smoothstep(10.0, 24.0, y - y_blur4)
            * (1.0 - smoothstep(0.20, 0.34, s))
        )
        prot_catch = np.clip(gaussian_blur_2d(catch_raw, 1.0, 0.0, 1.0) * 1.65, 0.0, 1.0)

        # Peachy skin color match inside head oval (excludes yellow-green hair & red ribbons)
        g_skin = (
            smoothstep(4.0, 15.0, rg)
            * smoothstep(2.0, 11.0, gb)
            * (1.0 - smoothstep(0.42, 0.56, s))
        )
        # Only touch bright face/cheek/jaw highlights (leaves dark eye lines, lashes, iris, smile line untouched)
        g_face_hi = smoothstep(130.0, 196.0, y)

        w_f_raw = sp_head * g_skin * g_face_hi * (1.0 - prot_catch) * fg_f
        w_f = gaussian_blur_2d(w_f_raw, 1.5, 0.0, 1.0) * (1.0 - prot_catch) * fg_f
        # Avoid double-damping at the chin/collar transition
        w_f = np.clip(w_f * (1.0 - w_j), 0.0, 1.0)

        # --- 3. Foreground-normalized local micro-contrast detail (ZERO silhouette halo) ---
        fg_eroded = morph_erode_bool(~blk, 3).astype(np.float32)
        fg_interior = gaussian_blur_2d(fg_eroded, 1.4, 0.0, 1.0) * fg_f
        num = gaussian_blur_2d(y * fg_f, 3.0, 0.0, 255.0)
        den = np.maximum(gaussian_blur_2d(fg_f, 3.0, 0.0, 1.0), 1e-3)
        y_local = num / den
        detail = np.clip(y - y_local, -26.0, 26.0)

        w_jacket_all[fi] = w_j
        w_face_all[fi] = w_f
        detail_all[fi] = detail
        interior_all[fi] = fg_interior

    return bg_black, w_jacket_all, w_face_all, detail_all, interior_all


def apply_tier(
    frames_c0: np.ndarray,
    bg_black: np.ndarray,
    w_jacket_all: np.ndarray,
    w_face_all: np.ndarray,
    detail_all: np.ndarray,
    interior_all: np.ndarray,
    cfg: TierConfig,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """
    Apply a single deterministic EXP-004 tier to all 121 frames.
    Returns (out_rgb_u8, preserve_mask, black_mask).
    """
    n, h, w, _ = frames_c0.shape
    out_u8 = np.empty_like(frames_c0)
    preserve_mask = np.empty((n, h, w), dtype=bool)
    black_mask = np.empty((n, h, w), dtype=bool)

    span = 255.0 - cfg.y_anchor
    ceil_span = cfg.y_ceil - cfg.y_anchor

    for fi in range(n):
        fr = frames_c0[fi].astype(np.float32)
        blk = bg_black[fi]
        wj = w_jacket_all[fi]
        wf = w_face_all[fi]
        det = detail_all[fi]
        intr = interior_all[fi]

        r, g, b = fr[..., 0], fr[..., 1], fr[..., 2]
        y = 0.299 * r + 0.587 * g + 0.114 * b

        # 1. Smooth soft-knee jacket luminance compression
        u = np.clip((y - cfg.y_anchor) / span, 0.0, 1.0)
        ug = np.power(u, cfg.gamma)
        y_comp_j = cfg.y_anchor + ceil_span * ((1.0 + cfg.knee_k) * ug) / (1.0 + cfg.knee_k * ug)
        # Only compress downward (never lift dark shadows)
        y_comp_j = np.minimum(y, y_comp_j)

        # Blend original Y with compressed jacket Y using smooth weight wj
        y_after_j = y * (1.0 - wj) + y_comp_j * wj
        # Add foreground-normalized local micro-contrast inside dimmed jacket interior
        y_after_j = np.clip(y_after_j + wj * intr * cfg.detail_gain * det, 0.0, 255.0)

        # 2. Separate gentle face/cheek highlight attenuation
        face_scale = 1.0 - cfg.face_atten * wf
        y_target = np.clip(y_after_j * face_scale, 0.0, 255.0)

        # Scale RGB smoothly to y_target
        scale = y_target / np.maximum(y, 1.0)
        rgb_s = fr * scale[..., None]

        # 3. Gentle chroma retention for light-pink peony embroidery & rosy face blush
        chroma_boost = cfg.jacket_chroma_boost * wj + cfg.face_blush_keep * wf
        rgb_c = y_target[..., None] + (rgb_s - y_target[..., None]) * (1.0 + chroma_boost[..., None])

        # 4. Subtle luma-neutral warm-white guard on dimmed jacket cloth (prevents POV LED blue-gray shift)
        rgb_c[..., 0] *= 1.0 + cfg.warm_r * wj
        rgb_c[..., 1] *= 1.0 + cfg.warm_g * wj
        rgb_c[..., 2] *= 1.0 + cfg.warm_b * wj

        # 5. Strict pure-black background lock (ZERO lifted edge halo!)
        rgb_c[blk] = 0.0
        fr_out = np.clip(np.round(rgb_c), 0.0, 255.0).astype(np.uint8)
        fr_out[blk] = 0
        out_u8[fi] = fr_out

        # Bit-for-bit YUV passthrough on completely unmodified foreground pixels (skirt, hair, shoes, eyes)
        w_tot = wj + wf
        preserve_mask[fi] = (~blk) & (w_tot < 0.002)
        black_mask[fi] = blk | (fr_out.max(axis=-1) == 0)

    return out_u8, preserve_mask, black_mask


def build_reference_eval_masks(frames_c0: np.ndarray) -> Dict[str, Any]:
    """
    Build fixed reference pixel masks from C0 so C0/C1/C2/C3 are evaluated on the
    EXACT same white-jacket cloth, face/cheek highlight, eye catchlight, and red-skirt pixels.
    """
    jacket_masks: Dict[int, np.ndarray] = {}
    pure_cloth_masks: Dict[int, np.ndarray] = {}
    face_skin_masks: Dict[int, np.ndarray] = {}
    face_hi_masks: Dict[int, np.ndarray] = {}
    catchlight_masks: Dict[int, np.ndarray] = {}
    red_skirt_masks: Dict[int, np.ndarray] = {}

    for fi in REF_KEYFRAMES:
        # 1. White jacket cloth mask: exact build_controls.py definition on C0 (Y_C0 >= 110 in WHITE_JACKET_ROIS)
        x0, y0, x1, y1 = WHITE_JACKET_ROIS[fi]
        jp = frames_c0[fi, y0:y1, x0:x1].astype(np.float32)
        yp = luma_bt601(jp)
        js = (jp.max(axis=-1) - jp.min(axis=-1)) / (jp.max(axis=-1) + 1e-6)
        jgb = jp[..., 1] - jp[..., 2]
        jacket_masks[fi] = yp >= 110.0
        # Pure cloth subset inside WHITE_JACKET_ROIS (excludes protected yellow-green hair / raised hand pixels)
        pure_cloth_masks[fi] = (yp >= 110.0) & (js < 0.45) & (jgb < 16.0)

        # 2. Face/cheek skin & bright cheek highlight masks inside FACE_CHEEK_ROIS
        fx0, fy0, fx1, fy1 = FACE_CHEEK_ROIS[fi]
        fp = frames_c0[fi, fy0:fy1, fx0:fx1].astype(np.float32)
        fr, fg, fb = fp[..., 0], fp[..., 1], fp[..., 2]
        fy = 0.299 * fr + 0.587 * fg + 0.114 * fb
        fs = (fp.max(axis=-1) - fp.min(axis=-1)) / (fp.max(axis=-1) + 1e-6)
        skin = (fy >= 145.0) & ((fr - fg) > 10.0) & ((fg - fb) > 5.0) & (fs < 0.45)
        face_skin_masks[fi] = skin
        face_hi_masks[fi] = skin & (fy >= 175.0)

        # Crisp specular eye catchlight dots inside upper eye band (Y >= 210, low sat, dark iris neighbor, local spike)
        fy_u8 = np.clip(np.round(fy), 0, 255).astype(np.uint8)
        fy_min9 = min_filter_u8(fy_u8, 9)
        fy_b4 = gaussian_blur_2d(fy, 4.0, 0.0, 255.0)
        rel_y = np.arange(fy1 - fy0)[:, None] + fy0
        catchlight_masks[fi] = (
            (rel_y >= 245) & (rel_y <= 305) & (fy >= 205.0) & (fy_min9 < 105.0) & ((fy - fy_b4) > 18.0) & (fs < 0.25)
        )

        # 3. Saturated orange-red pleated skirt mask inside RED_SKIRT_ROIS
        sx0, sy0, sx1, sy1 = RED_SKIRT_ROIS[fi]
        sp = frames_c0[fi, sy0:sy1, sx0:sx1].astype(np.float32)
        sr, sg, sb = sp[..., 0], sp[..., 1], sp[..., 2]
        ss = (sp.max(axis=-1) - sp.min(axis=-1)) / (sp.max(axis=-1) + 1e-6)
        red_skirt_masks[fi] = (sp.max(axis=-1) > 10.0) & ((sr - sg) > 35.0) & (ss >= 0.45)

    return {
        "bg_black": frames_c0.max(axis=-1) <= 2,
        "jacket_masks": jacket_masks,
        "pure_cloth_masks": pure_cloth_masks,
        "face_skin_masks": face_skin_masks,
        "face_hi_masks": face_hi_masks,
        "catchlight_masks": catchlight_masks,
        "red_skirt_masks": red_skirt_masks,
    }


def compute_exp004_metrics(
    frames: np.ndarray,
    ref_masks: Dict[str, Any],
    c0_summary: Dict[str, Any] | None = None,
) -> Dict[str, Any]:
    """Compute comprehensive ROI, background-lock, and temporal smoothness metrics."""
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
            res["gt15_pct_avg"] = round(float(gt15.mean()), 3)
            res["gt15_pct_max"] = round(float(gt15.max()), 3)
        return res

    top_beam_45 = y_all[:, 0:45, 300:660]
    top_beam_60 = y_all[:, 0:60, 300:660]
    corners_all_4 = np.concatenate(
        [
            y_all[:, 0:60, 0:60].reshape(n, -1),
            y_all[:, 0:60, 900:960].reshape(n, -1),
            y_all[:, 900:960, 0:60].reshape(n, -1),
            y_all[:, 900:960, 900:960].reshape(n, -1),
        ],
        axis=1,
    )
    floor_refl_925 = y_all[:, 925:960, 240:720]

    # Pure-black background lock verification on exact C0 black pixels
    bg_blk = ref_masks["bg_black"]
    bg_max_rgb = frames.max(axis=-1)[bg_blk]
    bg_lock = {
        "c0_black_px_total": int(bg_blk.sum()),
        "post_encode_median_maxrgb": round(float(np.median(bg_max_rgb)), 3),
        "post_encode_gt0_pct": round(float((bg_max_rgb > 0).mean() * 100.0), 4),
        "post_encode_gt2_pct": round(float((bg_max_rgb > 2).mean() * 100.0), 4),
        "post_encode_gt5_pct": round(float((bg_max_rgb > 5).mean() * 100.0), 4),
        "post_encode_p999_maxrgb": round(float(np.percentile(bg_max_rgb, 99.9)), 2),
    }

    # White jacket ROI metrics (evaluated on exact C0 cloth mask Y_C0 >= 110)
    wj_by_frame: Dict[str, Any] = {}
    wj_ymean_l: List[float] = []
    wj_p95_l: List[float] = []
    wj_pure_p95_l: List[float] = []
    wj_ge245_l: List[float] = []
    wj_chroma_l: List[float] = []
    wj_warm_l: List[float] = []
    for fi in REF_KEYFRAMES:
        x0, y0, x1, y1 = WHITE_JACKET_ROIS[fi]
        patch = frames[fi, y0:y1, x0:x1].astype(np.float32)
        yp = luma_bt601(patch)
        m = ref_masks["jacket_masks"][fi]
        mp = ref_masks["pure_cloth_masks"][fi]
        yc = yp[m]
        pc = patch[m]
        chroma = pc.max(axis=-1) - pc.min(axis=-1)
        warm_rg_vs_b = 0.5 * (pc[:, 0] + pc[:, 1]) - pc[:, 2]
        ym = float(yc.mean())
        p95 = float(np.percentile(yc, 95))
        pure_p95 = float(np.percentile(yp[mp], 95))
        ge245 = float((yc >= 245.0).mean() * 100.0)
        cm = float(chroma.mean())
        wm = float(warm_rg_vs_b.mean())
        wj_ymean_l.append(ym)
        wj_p95_l.append(p95)
        wj_pure_p95_l.append(pure_p95)
        wj_ge245_l.append(ge245)
        wj_chroma_l.append(cm)
        wj_warm_l.append(wm)
        wj_by_frame[f"F{fi:03d}"] = {
            "roi": [x0, y0, x1, y1],
            "cloth_px": int(m.sum()),
            "luma_mean": round(ym, 2),
            "luma_p95": round(p95, 2),
            "pure_cloth_luma_p95": round(pure_p95, 2),
            "ge245_pct": round(ge245, 3),
            "chroma_mean": round(cm, 2),
            "warm_rg_minus_b_mean": round(wm, 2),
        }

    # Face/cheek ROI metrics (skin Y_C0 >= 145 & cheek highlight Y_C0 >= 175)
    fc_by_frame: Dict[str, Any] = {}
    fc_skin_ym_l: List[float] = []
    fc_hi_ym_l: List[float] = []
    fc_p95_l: List[float] = []
    fc_ge245_l: List[float] = []
    catch_ym_l: List[float] = []
    for fi in REF_KEYFRAMES:
        fx0, fy0, fx1, fy1 = FACE_CHEEK_ROIS[fi]
        patch = frames[fi, fy0:fy1, fx0:fx1].astype(np.float32)
        yp = luma_bt601(patch)
        m_skin = ref_masks["face_skin_masks"][fi]
        m_hi = ref_masks["face_hi_masks"][fi]
        m_cat = ref_masks["catchlight_masks"][fi]
        ym_skin = float(yp[m_skin].mean())
        ym_hi = float(yp[m_hi].mean())
        p95_skin = float(np.percentile(yp[m_skin], 95))
        ge245_skin = float((yp[m_skin] >= 245.0).mean() * 100.0)
        fc_skin_ym_l.append(ym_skin)
        fc_hi_ym_l.append(ym_hi)
        fc_p95_l.append(p95_skin)
        fc_ge245_l.append(ge245_skin)
        cat_ym = float(yp[m_cat].mean()) if m_cat.any() else None
        if cat_ym is not None:
            catch_ym_l.append(cat_ym)
        fc_by_frame[f"F{fi:03d}"] = {
            "roi": [fx0, fy0, fx1, fy1],
            "skin_px": int(m_skin.sum()),
            "skin_luma_mean": round(ym_skin, 2),
            "cheek_hi_px": int(m_hi.sum()),
            "cheek_hi_luma_mean": round(ym_hi, 2),
            "skin_luma_p95": round(p95_skin, 2),
            "skin_ge245_pct": round(ge245_skin, 3),
            "eye_catchlight_px": int(m_cat.sum()),
            "eye_catchlight_luma_mean": round(cat_ym, 2) if cat_ym is not None else None,
        }

    # Orange-red pleated skirt ROI metrics
    rs_by_frame: Dict[str, Any] = {}
    rs_ym_l: List[float] = []
    rs_p95_l: List[float] = []
    rs_chroma_l: List[float] = []
    for fi in REF_KEYFRAMES:
        sx0, sy0, sx1, sy1 = RED_SKIRT_ROIS[fi]
        patch = frames[fi, sy0:sy1, sx0:sx1].astype(np.float32)
        yp = luma_bt601(patch)
        m_red = ref_masks["red_skirt_masks"][fi]
        yr = yp[m_red]
        pr = patch[m_red]
        ym_r = float(yr.mean())
        p95_r = float(np.percentile(yr, 95))
        cm_r = float((pr.max(axis=-1) - pr.min(axis=-1)).mean())
        rs_ym_l.append(ym_r)
        rs_p95_l.append(p95_r)
        rs_chroma_l.append(cm_r)
        rs_by_frame[f"F{fi:03d}"] = {
            "roi": [sx0, sy0, sx1, sy1],
            "red_px": int(m_red.sum()),
            "luma_mean": round(ym_r, 2),
            "luma_p95": round(p95_r, 2),
            "chroma_mean": round(cm_r, 2),
        }

    # Temporal smoothness across all 121 frames on torso/jacket band (y=385..535, x=300..660, non-black)
    torso_band_y = y_all[:, 385:535, 300:660]
    torso_fg = ~bg_blk[:, 385:535, 300:660]
    frame_means = np.array(
        [float(torso_band_y[i][torso_fg[i]].mean()) for i in range(n)],
        dtype=np.float32,
    )
    diffs = np.abs(np.diff(frame_means))
    second_diffs = np.abs(np.diff(frame_means, n=2))

    summary: Dict[str, Any] = {
        "top_beam_y0_45_x300_660": roi_stats(top_beam_45),
        "top_beam_y0_60_x300_660": roi_stats(top_beam_60),
        "corners_all_4": roi_stats(corners_all_4),
        "floor_reflection_y925_960_x240_720": roi_stats(floor_refl_925, include_gt15=True),
        "pure_black_lock": bg_lock,
        "white_jacket_summary": {
            "luma_mean_min": round(min(wj_ymean_l), 2),
            "luma_mean_avg": round(float(np.mean(wj_ymean_l)), 2),
            "luma_mean_max": round(max(wj_ymean_l), 2),
            "luma_p95_avg": round(float(np.mean(wj_p95_l)), 2),
            "luma_p95_max": round(max(wj_p95_l), 2),
            "pure_cloth_p95_avg": round(float(np.mean(wj_pure_p95_l)), 2),
            "pure_cloth_p95_max": round(max(wj_pure_p95_l), 2),
            "ge245_pct_avg": round(float(np.mean(wj_ge245_l)), 3),
            "ge245_pct_max": round(max(wj_ge245_l), 3),
            "chroma_mean_avg": round(float(np.mean(wj_chroma_l)), 2),
            "warm_rg_minus_b_avg": round(float(np.mean(wj_warm_l)), 2),
        },
        "white_jacket_by_frame": wj_by_frame,
        "face_cheek_summary": {
            "skin_luma_mean_avg": round(float(np.mean(fc_skin_ym_l)), 2),
            "cheek_hi_luma_mean_avg": round(float(np.mean(fc_hi_ym_l)), 2),
            "skin_luma_p95_avg": round(float(np.mean(fc_p95_l)), 2),
            "skin_luma_p95_max": round(max(fc_p95_l), 2),
            "skin_ge245_pct_max": round(max(fc_ge245_l), 3),
            "eye_catchlight_luma_mean_avg": round(float(np.mean(catch_ym_l)), 2) if catch_ym_l else None,
        },
        "face_cheek_by_frame": fc_by_frame,
        "red_skirt_summary": {
            "luma_mean_avg": round(float(np.mean(rs_ym_l)), 2),
            "luma_p95_avg": round(float(np.mean(rs_p95_l)), 2),
            "chroma_mean_avg": round(float(np.mean(rs_chroma_l)), 2),
        },
        "red_skirt_by_frame": rs_by_frame,
        "temporal_smoothness_torso_121f": {
            "mean_abs_frame_delta_y": round(float(diffs.mean()), 3),
            "max_abs_frame_delta_y": round(float(diffs.max()), 3),
            "mean_abs_2nd_diff_y": round(float(second_diffs.mean()), 3),
            "max_abs_2nd_diff_y": round(float(second_diffs.max()), 3),
        },
    }

    if c0_summary is not None:
        c0_wj = c0_summary["white_jacket_summary"]["luma_mean_avg"]
        c0_fc_hi = c0_summary["face_cheek_summary"]["cheek_hi_luma_mean_avg"]
        c0_fc_p95 = c0_summary["face_cheek_summary"]["skin_luma_p95_avg"]
        c0_rs = c0_summary["red_skirt_summary"]["luma_mean_avg"]
        c0_cat = c0_summary["face_cheek_summary"]["eye_catchlight_luma_mean_avg"]

        summary["white_jacket_summary"]["delta_vs_c0_pct"] = round(
            (summary["white_jacket_summary"]["luma_mean_avg"] - c0_wj) / c0_wj * 100.0, 2
        )
        summary["face_cheek_summary"]["cheek_hi_delta_vs_c0_pct"] = round(
            (summary["face_cheek_summary"]["cheek_hi_luma_mean_avg"] - c0_fc_hi) / c0_fc_hi * 100.0, 2
        )
        summary["face_cheek_summary"]["skin_p95_delta_vs_c0_pct"] = round(
            (summary["face_cheek_summary"]["skin_luma_p95_avg"] - c0_fc_p95) / c0_fc_p95 * 100.0, 2
        )
        if c0_cat and summary["face_cheek_summary"]["eye_catchlight_luma_mean_avg"] is not None:
            summary["face_cheek_summary"]["eye_catchlight_delta_vs_c0_pct"] = round(
                (summary["face_cheek_summary"]["eye_catchlight_luma_mean_avg"] - c0_cat) / c0_cat * 100.0, 2
            )
        rs_deltas: List[float] = []
        for fi in REF_KEYFRAMES:
            k = f"F{fi:03d}"
            c0_r_f = c0_summary["red_skirt_by_frame"][k]["luma_mean"]
            cur_r_f = summary["red_skirt_by_frame"][k]["luma_mean"]
            dp = (cur_r_f - c0_r_f) / c0_r_f * 100.0
            summary["red_skirt_by_frame"][k]["delta_vs_c0_pct"] = round(dp, 2)
            rs_deltas.append(abs(dp))
        summary["red_skirt_summary"]["delta_vs_c0_pct"] = round(
            (summary["red_skirt_summary"]["luma_mean_avg"] - c0_rs) / c0_rs * 100.0, 2
        )
        summary["red_skirt_summary"]["max_abs_frame_delta_vs_c0_pct"] = round(max(rs_deltas), 2)

    return summary


def generate_verification_pngs(
    verify_dir: Path,
    clips_frames: Dict[str, np.ndarray],
) -> List[str]:
    """Generate the 4 required visual verification PNGs under verify/."""
    verify_dir.mkdir(parents=True, exist_ok=True)
    generated: List[str] = []
    cols = [
        ("C0", "C0 Clip C (Source)", (255, 220, 90)),
        ("C1", "C1 Jacket ~Y130", (100, 225, 255)),
        ("C2", "C2 Jacket ~Y105 (Primary)", (110, 255, 145)),
        ("C3", "C3 Jacket ~Y085 (Probe)", (255, 165, 115)),
    ]

    # 1. compare_C0_C1_C2_C3_keyframes.png (4 cols x 4 keyframes: F000 / F036 / F060 / F120)
    cell = 440
    hdr = 34
    gap = 4
    canvas = Image.new("RGB", (cell * 4 + gap * 3, (cell + hdr) * len(COMPARE_KEYFRAMES)), (16, 16, 20))
    dr = ImageDraw.Draw(canvas)
    for r_i, fi in enumerate(COMPARE_KEYFRAMES):
        yt = r_i * (cell + hdr)
        for c_i, (cid, title, color) in enumerate(cols):
            xl = c_i * (cell + gap)
            im = Image.fromarray(clips_frames[cid][fi]).resize((cell, cell), Image.Resampling.LANCZOS)
            canvas.paste(im, (xl, yt + hdr))
            dr.text((xl + 10, yt + 9), f"F{fi:03d} ({fi/24.0:.2f}s) | {title}", fill=color)
    p1 = verify_dir / "compare_C0_C1_C2_C3_keyframes.png"
    canvas.save(p1)
    generated.append(p1.name)

    def make_zoom_grid(filename: str, rows: List[Tuple[int, Tuple[int, int, int, int], str]]) -> str:
        cw = rows[0][1][2] - rows[0][1][0]
        ch = rows[0][1][3] - rows[0][1][1]
        zw, zh = cw * 3, ch * 3
        hdr_z = 30
        img = Image.new("RGB", (zw * 4 + gap * 3, (zh + hdr_z) * len(rows)), (16, 16, 20))
        dr_z = ImageDraw.Draw(img)
        for r_i, (fi, (x0, y0, x1, y1), rtitle) in enumerate(rows):
            yt = r_i * (zh + hdr_z)
            for c_i, (cid, tag, color) in enumerate(cols):
                xl = c_i * (zw + gap)
                crop = Image.fromarray(clips_frames[cid][fi, y0:y1, x0:x1]).resize(
                    (zw, zh), Image.Resampling.NEAREST
                )
                img.paste(crop, (xl, yt + hdr_z))
                dr_z.text((xl + 8, yt + 8), f"{rtitle} | {tag}", fill=color)
        out_p = verify_dir / filename
        img.save(out_p)
        return out_p.name

    # 2. zoom_jacket_peony_buttons.png (3x zoom of jacket, peony embroidery, turquoise/gold buttons, collar/jaw seam)
    rows_jacket = [
        (0, (375, 330, 585, 535), "F000 Jacket, Peony, Turquoise/Gold Buttons & Collar/Jaw (3x)"),
        (60, (395, 325, 605, 530), "F060 Turned Jacket, Sleeve Fold, Peony & Collar/Jaw (3x)"),
    ]
    generated.append(make_zoom_grid("zoom_jacket_peony_buttons.png", rows_jacket))

    # 3. zoom_face_eyes_smile.png (3x zoom of face, eyes/catchlights, pink blush, jaw & smile)
    rows_face = [
        (0, (385, 220, 575, 360), "F000 Face, Eyes/Catchlights, Blush & Smile (3x)"),
        (60, (405, 215, 595, 355), "F060 Turned Face, Eyes/Catchlights, Blush & Jaw (3x)"),
    ]
    generated.append(make_zoom_grid("zoom_face_eyes_smile.png", rows_face))

    # 4. zoom_skirt_and_edges.png (3x zoom of orange-red skirt + gold koi/peony + outer sleeve/pure-black border)
    rows_skirt = [
        (0, (355, 605, 595, 815), "F000 Orange-Red Pleated Skirt & Gold Koi/Peony (3x)"),
        (60, (375, 605, 615, 815), "F060 Turned Orange-Red Skirt & Gold Embroidery (3x)"),
        (0, (240, 390, 480, 530), "F000 Left Fluffy White Sleeve & Pure-Black Border (3x)"),
        (60, (515, 315, 755, 455), "F060 Raised White Sleeve, Hand & Pure-Black Border (3x)"),
    ]
    # Note: make_zoom_grid uses uniform crop dimensions; split into 210px height (or normalize heights to 180px)
    rows_skirt_norm = [
        (0, (355, 625, 595, 805), "F000 Orange-Red Pleated Skirt & Gold Koi/Peony (3x)"),
        (60, (375, 625, 615, 805), "F060 Turned Orange-Red Skirt & Gold Embroidery (3x)"),
        (0, (240, 375, 480, 555), "F000 Left Fluffy White Sleeve & Pure-Black Border (3x)"),
        (60, (505, 300, 745, 480), "F060 Raised White Sleeve, Hand & Pure-Black Border (3x)"),
    ]
    generated.append(make_zoom_grid("zoom_skirt_and_edges.png", rows_skirt_norm))

    return generated


def evaluate_thresholds(
    probes: Dict[str, Dict[str, Any]],
    metrics: Dict[str, Dict[str, Any]],
) -> Dict[str, Any]:
    """Check every required parity & ROI threshold for C1, C2, C3."""
    checks: Dict[str, Any] = {}
    all_pass = True
    c0_probe = probes["C0"]

    for cfg in TIERS:
        tid = cfg.tier_id
        pr = probes[tid]
        mt = metrics[tid]

        wj_ym = mt["white_jacket_summary"]["luma_mean_avg"]
        wj_p95_avg = mt["white_jacket_summary"]["luma_p95_avg"]
        wj_pure_p95_max = mt["white_jacket_summary"]["pure_cloth_p95_max"]
        fc_hi_drop = -mt["face_cheek_summary"]["cheek_hi_delta_vs_c0_pct"]
        rs_delta = abs(mt["red_skirt_summary"]["delta_vs_c0_pct"])
        rs_frame_max = mt["red_skirt_summary"]["max_abs_frame_delta_vs_c0_pct"]
        top_med = mt["top_beam_y0_45_x300_660"]["median_max"]
        fl_med = mt["floor_reflection_y925_960_x240_720"]["median_max"]

        parity_ok = (
            pr["codec_name"] == "h264"
            and pr["profile"] == "High"
            and pr["width"] == 960
            and pr["height"] == 960
            and pr["r_frame_rate"] == "24/1"
            and pr["avg_frame_rate"] == "24/1"
            and pr["nb_frames"] == 121
            and abs(pr["duration_s"] - 5.041667) < 1e-4
            and pr["pix_fmt"] == "yuv420p"
            and pr["audio_stream_count"] == 0
            and pr["faststart_moov_before_mdat"] is True
            and pr["time_base"] == c0_probe["time_base"]
        )

        tier_checks = {
            "ffprobe_parity": parity_ok,
            "top_beam_median_zero": top_med == 0.0,
            "floor_reflection_median_zero": fl_med == 0.0,
            "white_jacket_ymean_in_range": cfg.target_jacket_ymean_lo <= wj_ym <= cfg.target_jacket_ymean_hi,
            "white_jacket_p95_avg_ok": wj_p95_avg <= cfg.target_jacket_p95_max,
            "pure_cloth_p95_max_ok": wj_pure_p95_max <= cfg.target_jacket_p95_max,
            "face_cheek_hi_drop_in_range": cfg.target_face_hi_drop_lo <= fc_hi_drop <= cfg.target_face_hi_drop_hi,
            "red_skirt_ymean_delta_le_3pct": rs_delta <= 3.0 and rs_frame_max <= 3.0,
        }
        tier_checks["all_passed"] = all(tier_checks.values())
        if not tier_checks["all_passed"]:
            all_pass = False
        checks[tid] = tier_checks

    checks["overall_all_passed"] = all_pass
    return checks


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Build deterministic offline EXP-004 graded white-garment highlight-compression control MP4s."
    )
    parser.add_argument("--input", required=True, help="Path to source Clip C (EXP-002-black-bg-no-reflection.mp4).")
    parser.add_argument(
        "--output-dir",
        "--out-dir",
        dest="output_dir",
        default=".",
        help="Output directory for EXP-004 MP4s, metrics, and verify PNGs.",
    )
    parser.add_argument("--ffmpeg", default="ffmpeg", help="Path to ffmpeg executable.")
    parser.add_argument("--ffprobe", default="ffprobe", help="Path to ffprobe executable.")
    parser.add_argument("--encoder", default="auto", help="H.264 encoder: auto, libx264, h264_nvenc, libopenh264.")
    parser.add_argument("--skip-fingerprint-check", action="store_true", help="Skip strict Clip C SHA-256 assertion.")
    parser.add_argument("--skip-verify", action="store_true", help="Skip verification PNGs and post-encode metrics.")
    args = parser.parse_args()

    t_start = time.time()
    src_path = Path(args.input).resolve()
    out_dir = Path(args.output_dir).resolve()
    verify_dir = out_dir / "verify"
    out_dir.mkdir(parents=True, exist_ok=True)

    ffmpeg_bin = args.ffmpeg if Path(args.ffmpeg).exists() else (shutil.which(args.ffmpeg) or args.ffmpeg)
    ffprobe_bin = args.ffprobe if Path(args.ffprobe).exists() else (shutil.which(args.ffprobe) or args.ffprobe)

    print("[1/5] Probing & verifying source Clip C (C0)...")
    probe_c0 = probe_video(ffprobe_bin, src_path)
    if not args.skip_fingerprint_check:
        if probe_c0["size_bytes"] != EXPECTED_C0_SIZE or probe_c0["sha256"] != EXPECTED_C0_SHA256:
            raise RuntimeError(
                f"Clip C fingerprint mismatch: got size={probe_c0['size_bytes']} sha256={probe_c0['sha256']}"
            )
    frames_c0 = decode_rgb_frames(ffmpeg_bin, src_path, probe_c0["width"], probe_c0["height"])
    orig_yuv = decode_yuv420p_frames(ffmpeg_bin, src_path, probe_c0["width"], probe_c0["height"])
    assert frames_c0.shape == (121, 960, 960, 3), f"Unexpected C0 shape: {frames_c0.shape}"

    print("[2/5] Computing smooth selective garment/face weight maps & foreground-normalized detail (121 frames)...")
    t_feat = time.time()
    priors = build_spatial_priors(960, 960)
    bg_black, w_jacket_all, w_face_all, detail_all, interior_all = precompute_frame_features(frames_c0, priors)
    print(f"      Feature maps computed in {time.time() - t_feat:.2f}s")

    print("[3/5] Generating & encoding C1 / C2 / C3 control MP4s...")
    out_paths: Dict[str, Path] = {}
    encoders_used: Dict[str, str] = {}
    for cfg in TIERS:
        t_tier = time.time()
        rgb_tier, pres_mask, blk_mask = apply_tier(
            frames_c0, bg_black, w_jacket_all, w_face_all, detail_all, interior_all, cfg
        )
        yuv_bytes = rgb_to_yuv420p_with_passthrough(rgb_tier, orig_yuv, pres_mask, blk_mask)
        out_p = out_dir / cfg.filename
        enc = encode_yuv420p_bytes(ffmpeg_bin, yuv_bytes, 960, 960, out_p, fps=24, encoder=args.encoder)
        out_paths[cfg.tier_id] = out_p
        encoders_used[cfg.tier_id] = enc
        print(f"      {cfg.tier_id} -> {cfg.filename} ({enc}, {time.time() - t_tier:.2f}s)")

    if args.skip_verify:
        print(f"Done in {time.time() - t_start:.2f}s (verify skipped).")
        return 0

    print("[4/5] Re-decoding final encoded MP4s for post-encode quantitative verification...")
    probes: Dict[str, Dict[str, Any]] = {"C0": probe_c0}
    decoded: Dict[str, np.ndarray] = {"C0": frames_c0}
    for cfg in TIERS:
        probes[cfg.tier_id] = probe_video(ffprobe_bin, out_paths[cfg.tier_id])
        decoded[cfg.tier_id] = decode_rgb_frames(ffmpeg_bin, out_paths[cfg.tier_id], 960, 960)

    ref_masks = build_reference_eval_masks(frames_c0)
    metrics_c0 = compute_exp004_metrics(decoded["C0"], ref_masks, c0_summary=None)
    metrics_all: Dict[str, Dict[str, Any]] = {"C0": metrics_c0}
    for cfg in TIERS:
        metrics_all[cfg.tier_id] = compute_exp004_metrics(decoded[cfg.tier_id], ref_masks, c0_summary=metrics_c0)

    threshold_checks = evaluate_thresholds(probes, metrics_all)

    print("[5/5] Generating 4 verification PNGs and exp004-metrics.json...")
    png_names = generate_verification_pngs(verify_dir, decoded)

    summary = {
        "task_id": "HP81-EXP004-PREP-21",
        "source_clip_id": "C0_EXP-002-black-bg-no-reflection",
        "encoder_used": encoders_used,
        "retention_policy": {
            "scope": "local_internal_device_blind_test_only",
            "retain_until": "2027-01-18",
            "deletion_requires": "ALOK_explicit_approval",
            "external_share_upload_commercial": "PROHIBITED",
        },
        "tier_configs": {
            cfg.tier_id: {
                "filename": cfg.filename,
                "label": cfg.label,
                "y_anchor": cfg.y_anchor,
                "y_ceil": cfg.y_ceil,
                "knee_k": cfg.knee_k,
                "gamma": cfg.gamma,
                "detail_gain": cfg.detail_gain,
                "jacket_chroma_boost": cfg.jacket_chroma_boost,
                "warm_guard_rgb": [cfg.warm_r, cfg.warm_g, cfg.warm_b],
                "face_atten": cfg.face_atten,
                "face_blush_keep": cfg.face_blush_keep,
            }
            for cfg in TIERS
        },
        "ffprobe_specs": probes,
        "roi_metrics": metrics_all,
        "threshold_checks": threshold_checks,
        "verification_images": [f"verify/{name}" for name in png_names],
    }

    metrics_path = out_dir / "exp004-metrics.json"
    metrics_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    print(f"\nCompleted in {time.time() - t_start:.2f}s | overall_all_passed={threshold_checks['overall_all_passed']}")
    for tid in ("C0", "C1", "C2", "C3"):
        pr = probes[tid]
        mt = metrics_all[tid]
        wj = mt["white_jacket_summary"]
        fc = mt["face_cheek_summary"]
        rs = mt["red_skirt_summary"]
        print(
            f"  {tid}: {pr['filename']} ({pr['size_bytes']} B) | "
            f"jacket Ymean={wj['luma_mean_avg']:.2f} p95_avg={wj['luma_p95_avg']:.2f} p95_max={wj['luma_p95_max']:.2f} | "
            f"face_hi={fc['cheek_hi_luma_mean_avg']:.2f} ({fc.get('cheek_hi_delta_vs_c0_pct', 0.0):+.2f}%) | "
            f"skirt={rs['luma_mean_avg']:.2f} ({rs.get('delta_vs_c0_pct', 0.0):+.2f}%, maxF={rs.get('max_abs_frame_delta_vs_c0_pct', 0.0):.2f}%)"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
