"""Deterministic offline generator for pure-black-background V1 turnaround working copy.

Usage:
  python make_blackbg_turnaround.py --input <turnaround.png> --output <blackbg.png> --verify-out <verify_3x.png>

Design rules:
  1. Preserves 100% original sRGB brightness and interior details of the character (no pre-darkening).
  2. Strips only the uniform light-gray studio backdrop (and faint neutral contact shadow under soles)
     to exact RGB(0, 0, 0), using connected-component flood fill + closed-form color unmixing on the
     2-px silhouette transition ring to avoid both gray halos and edge biting on white fur/socks.
"""
import argparse
import hashlib
import json
from collections import deque
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def fit_smooth_background(arr: np.ndarray) -> np.ndarray:
    """Fit a degree-2 2D polynomial per channel to the outer 24px border pixels."""
    h, w, _ = arr.shape
    mask = np.zeros((h, w), dtype=bool)
    mask[:24, :] = True
    mask[-24:, :] = True
    mask[:, :24] = True
    mask[:, -24:] = True
    ys, xs = np.where(mask)
    yn = (ys - h / 2.0) / (h / 2.0)
    xn = (xs - w / 2.0) / (w / 2.0)
    design = np.stack([np.ones_like(xn), xn, yn, xn * xn, xn * yn, yn * yn], axis=1)

    yy, xx = np.mgrid[0:h, 0:w]
    yyn = (yy - h / 2.0) / (h / 2.0)
    xxn = (xx - w / 2.0) / (w / 2.0)
    full_terms = [np.ones_like(xxn), xxn, yyn, xxn * xxn, xxn * yyn, yyn * yyn]

    bg = np.empty_like(arr, dtype=np.float32)
    for ch in range(3):
        vals = arr[ys, xs, ch]
        coef, *_ = np.linalg.lstsq(design, vals, rcond=None)
        plane = np.zeros((h, w), dtype=np.float32)
        for c, t in zip(coef, full_terms):
            plane += float(c) * t
        bg[:, :, ch] = plane
    return bg


def dilate_bool(mask: np.ndarray, radius: int) -> np.ndarray:
    out = mask.copy()
    for _ in range(radius):
        padded = np.pad(out, 1, mode="edge")
        out = (
            padded[:-2, :-2] | padded[:-2, 1:-1] | padded[:-2, 2:]
            | padded[1:-1, :-2] | padded[1:-1, 1:-1] | padded[1:-1, 2:]
            | padded[2:, :-2] | padded[2:, 1:-1] | padded[2:, 2:]
        )
    return out


def connected_bg_mask(cand_bg: np.ndarray, enclosed_seed: np.ndarray) -> np.ndarray:
    """4-connected flood fill from outer borders plus validated enclosed neutral backdrop pockets."""
    h, w = cand_bg.shape
    bg = np.zeros((h, w), dtype=bool)
    q = deque()

    # Seed from all 4 outer borders
    for x in range(w):
        if cand_bg[0, x] and not bg[0, x]:
            bg[0, x] = True
            q.append((0, x))
        if cand_bg[h - 1, x] and not bg[h - 1, x]:
            bg[h - 1, x] = True
            q.append((h - 1, x))
    for y in range(h):
        if cand_bg[y, 0] and not bg[y, 0]:
            bg[y, 0] = True
            q.append((y, 0))
        if cand_bg[y, w - 1] and not bg[y, w - 1]:
            bg[y, w - 1] = True
            q.append((y, w - 1))

    def bfs_expand():
        while q:
            cy, cx = q.popleft()
            if cy > 0 and cand_bg[cy - 1, cx] and not bg[cy - 1, cx]:
                bg[cy - 1, cx] = True
                q.append((cy - 1, cx))
            if cy + 1 < h and cand_bg[cy + 1, cx] and not bg[cy + 1, cx]:
                bg[cy + 1, cx] = True
                q.append((cy + 1, cx))
            if cx > 0 and cand_bg[cy, cx - 1] and not bg[cy, cx - 1]:
                bg[cy, cx - 1] = True
                q.append((cy, cx - 1))
            if cx + 1 < w and cand_bg[cy, cx + 1] and not bg[cy, cx + 1]:
                bg[cy, cx + 1] = True
                q.append((cy, cx + 1))

    bfs_expand()

    # Discover enclosed backdrop pockets (e.g., between legs, between arms/hair/ribbons)
    rem = enclosed_seed & (~bg)
    visited = np.zeros((h, w), dtype=bool)
    ys, xs = np.where(rem)
    for sy, sx in zip(ys.tolist(), xs.tolist()):
        if visited[sy, sx] or bg[sy, sx]:
            continue
        comp = []
        cq = deque([(sy, sx)])
        visited[sy, sx] = True
        while cq:
            cy, cx = cq.popleft()
            comp.append((cy, cx))
            for ny, nx in ((cy - 1, cx), (cy + 1, cx), (cy, cx - 1), (cy, cx + 1)):
                if 0 <= ny < h and 0 <= nx < w and rem[ny, nx] and not visited[ny, nx]:
                    visited[ny, nx] = True
                    cq.append((ny, nx))
        # Only accept enclosed pockets of >= 20 px that match pure backdrop closely
        if len(comp) >= 20:
            for cy, cx in comp:
                bg[cy, cx] = True
                q.append((cy, cx))
    bfs_expand()
    return bg


def local_fg_mean(arr: np.ndarray, core_mask: np.ndarray, radius: int = 3) -> tuple[np.ndarray, np.ndarray]:
    """Box-sum average of core foreground pixels in (2r+1)x(2r+1) window using integral images."""
    h, w, _ = arr.shape
    wt = core_mask.astype(np.float32)
    weighted = arr * wt[:, :, None]

    def box_sum(img2d: np.ndarray, r: int) -> np.ndarray:
        p = np.pad(img2d, ((r + 1, r), (r + 1, r)), mode="constant", constant_values=0.0)
        ii = p.cumsum(axis=0).cumsum(axis=1)
        return ii[2 * r + 1 :, 2 * r + 1 :] - ii[: -(2 * r + 1), 2 * r + 1 :] - ii[2 * r + 1 :, : -(2 * r + 1)] + ii[: -(2 * r + 1), : -(2 * r + 1)]

    wsum = box_sum(wt, radius)
    mean = np.zeros_like(arr, dtype=np.float32)
    valid = wsum > 0.5
    for ch in range(3):
        csum = box_sum(weighted[:, :, ch], radius)
        mean[:, :, ch] = np.where(valid, csum / np.maximum(wsum, 1.0), arr[:, :, ch])
    return mean, valid


def process_turnaround(in_path: Path, out_path: Path, verify_path: Path) -> dict:
    im = Image.open(in_path).convert("RGB")
    arr_u8 = np.array(im, dtype=np.uint8)
    arr = arr_u8.astype(np.float32)
    h, w, _ = arr.shape

    bg_model = fit_smooth_background(arr)
    diff = arr - bg_model
    dist = np.linalg.norm(diff, axis=2)
    chroma = arr.max(axis=2) - arr.min(axis=2)
    luma = 0.299 * arr[:, :, 0] + 0.587 * arr[:, :, 1] + 0.114 * arr[:, :, 2]
    bg_luma = 0.299 * bg_model[:, :, 0] + 0.587 * bg_model[:, :, 1] + 0.114 * bg_model[:, :, 2]

    # Candidate exterior background:
    # 1) Uniform light-gray backdrop (dist <= 9.0, chroma <= 6.0)
    # 2) Subtle neutral drop shadow directly under shoes in bottom band y >= 935 (chroma <= 7.0, darker than backdrop, luma >= 150)
    yy = np.arange(h)[:, None]
    cand_backdrop = (dist <= 9.0) & (chroma <= 6.0)
    cand_floor_shadow = (yy >= 935) & (chroma <= 7.0) & (luma <= bg_luma + 3.0) & (luma >= 150.0)
    cand_bg = cand_backdrop | cand_floor_shadow
    # Strict seed for enclosed neutral pockets (avoid ever matching warm pinkish white fur or bright white sclera)
    enclosed_seed = (dist <= 4.5) & (chroma <= 4.0)

    bg_mask = connected_bg_mask(cand_bg, enclosed_seed)

    # Identify 2-px foreground transition ring adjacent to background
    bg_dil2 = dilate_bool(bg_mask, 2)
    fg_mask = ~bg_mask
    ring = fg_mask & bg_dil2
    fg_core = fg_mask & (~bg_dil2)

    # Estimate local interior foreground color for unmixing
    fg_est, valid_est = local_fg_mean(arr, fg_core, radius=3)
    # Fallback wider radius if a thin hair tip has no core within radius 3
    if not np.all(valid_est[ring]):
        fg_est_wide, valid_wide = local_fg_mean(arr, fg_core, radius=6)
        use_wide = ring & (~valid_est) & valid_wide
        fg_est = np.where(use_wide[:, :, None], fg_est_wide, fg_est)
        valid_est = valid_est | valid_wide

    out = arr.copy()
    # Hard pure black RGB(0,0,0) on entire background mask
    out[bg_mask] = 0.0

    # Closed-form color unmixing on the 2-px silhouette transition ring
    # I = alpha * F_est + (1 - alpha) * B  =>  alpha = dot(I - B, F_est - B) / ||F_est - B||^2
    v = fg_est - bg_model
    norm2 = np.sum(v * v, axis=2)
    dot_iv = np.sum((arr - bg_model) * v, axis=2)
    alpha = np.where(norm2 > 16.0, np.clip(dot_iv / np.maximum(norm2, 1e-6), 0.0, 1.0), 1.0)
    # Snap tiny residual backdrop slivers (<0.08 alpha & low chroma) to pure black
    alpha = np.where((alpha < 0.08) & (chroma <= 10.0), 0.0, alpha)

    # Composite cleanly onto RGB(0,0,0): alpha * F_est, preserving smooth anti-aliasing with zero gray halo
    unmixed = np.clip(alpha[:, :, None] * fg_est, 0.0, 255.0)
    apply_ring = ring & valid_est & (norm2 > 16.0)
    out = np.where(apply_ring[:, :, None], unmixed, out)

    out_u8 = np.clip(np.rint(out), 0, 255).astype(np.uint8)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(out_u8, mode="RGB").save(out_path, format="PNG", optimize=True)

    # Verify interior foreground bit-for-bit preservation
    core_diff_max = int(np.abs(out_u8[fg_core].astype(np.int16) - arr_u8[fg_core].astype(np.int16)).max())
    bg_max_rgb = int(out_u8[bg_mask].max())
    bg_nonblack = int((out_u8[bg_mask] > 0).any(axis=1).sum())

    # Build 3x zoomed visual verification board across 6 critical regions
    # Columns: Original (light gray) | Pure-Black Result | 8x Dark-Boost Halo Check
    rois = [
        ("1. Front Antennae & Hair Tips", (160, 25, 420, 185)),
        ("2. Front White Fur Sleeve & Hand", (340, 440, 540, 620)),
        ("3. Front Red Ribbons & Hair", (320, 180, 520, 380)),
        ("4. Front White Socks & Red Shoes", (200, 825, 410, 990)),
        ("5. Side White Fur Sleeve & Hand", (650, 460, 860, 640)),
        ("6. Side White Socks & Red Shoe Sole", (620, 825, 830, 990)),
        ("7. Back White Socks & Red Shoe Heels", (1130, 825, 1340, 990)),
    ]
    scale = 3
    cell_w = 210 * scale
    cell_h = 180 * scale
    pad = 8
    hdr = 26
    board_w = 3 * (cell_w + pad) + pad
    board_h = len(rois) * (cell_h + hdr + pad) + pad
    board = Image.new("RGB", (board_w, board_h), (24, 24, 24))
    draw = ImageDraw.Draw(board)

    for ri, (title, (x0, y0, x1, y1)) in enumerate(rois):
        orig_crop = arr_u8[y0:y1, x0:x1]
        res_crop = out_u8[y0:y1, x0:x1]
        boost_crop = np.clip(res_crop.astype(np.int32) * 8, 0, 255).astype(np.uint8)
        panels = [
            (orig_crop, f"{title} | Original V1"),
            (res_crop, f"{title} | Black-BG V1 (3x)"),
            (boost_crop, f"{title} | 8x Dark-Boost Halo Check"),
        ]
        yb = pad + ri * (cell_h + hdr + pad)
        for ci, (crop, lbl) in enumerate(panels):
            xb = pad + ci * (cell_w + pad)
            draw.text((xb + 4, yb + 4), lbl, fill=(240, 240, 240))
            im_c = Image.fromarray(crop)
            # Maintain aspect ratio inside cell_w x cell_h with NEAREST 3x zoom
            cw, ch = im_c.size
            zw, zh = min(cell_w, cw * scale), min(cell_h, ch * scale)
            im_z = im_c.resize((zw, zh), Image.Resampling.NEAREST)
            board.paste(im_z, (xb, yb + hdr))

    board.save(verify_path, format="PNG", optimize=True)

    return {
        "inputSizeBytes": in_path.stat().st_size,
        "inputSha256": sha256_file(in_path),
        "outputSizeBytes": out_path.stat().st_size,
        "outputSha256": sha256_file(out_path),
        "verifySizeBytes": verify_path.stat().st_size,
        "verifySha256": sha256_file(verify_path),
        "width": w,
        "height": h,
        "bgPixels": int(bg_mask.sum()),
        "bgPct": round(float(bg_mask.mean() * 100.0), 2),
        "ringPixels": int(ring.sum()),
        "fgCorePixels": int(fg_core.sum()),
        "fgCoreMaxAbsDiff": core_diff_max,
        "bgMaxRgb": bg_max_rgb,
        "bgNonBlackPixels": bg_nonblack,
    }


def main():
    parser = argparse.ArgumentParser(description="Create pure RGB(0,0,0) background working copy of V1 turnaround.")
    parser.add_argument("--input", required=True, type=Path, help="Read-only source turnaround PNG")
    parser.add_argument("--output", required=True, type=Path, help="Output black-background PNG")
    parser.add_argument("--verify-out", required=True, type=Path, help="Output 3x verification contact sheet PNG")
    args = parser.parse_args()
    summary = process_turnaround(args.input, args.output, args.verify_out)
    print(json.dumps(summary, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
