#!/usr/bin/env python3
"""
Bird's-Eye X-Ray Visual QA Renderer for 4-layer Iso21 RPG Maps.

Overlays all critical runtime masks & metadata anchors onto `{scene}_base_clean.png` in crisp nearest-neighbor
upscale so developers & AI agents can visually spot clipping, drowning spawns, or bad occluders in 1 glance:
  - Subtle green tint  : Walkable road (walk.R >= 134)
  - Subtle blue tint   : Stepped water mask (water.R >= 90)
  - Bright red pixels  : ILLEGAL walk ∩ water overlap OR depth16 SOLID traps
  - Magenta outline    : depth16 SOLID occluders (G < 64)
  - Cyan outline       : depth16 Bayer X-Ray canopies/eaves (G >= 64)
  - Green/Red markers  : Valid (green) vs invalid/wet/blocked (red) spawn/door/NPC anchors

Usage:
  python scripts/render_placement_xray.py --map-dir ./maps --data-dir ./data --scene demo_town --out xray_demo.png
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from audit_iso21_maps import _resolve_layer, collect_meta_anchors, find_depth16_traps


def render_xray(
    base_path: Path,
    data_dir: Path,
    out_path: Path,
    scale: int = 3,
    walk_min_r: int = 134,
    water_min_r: int = 90,
    anchor_min_r: int = 140,
) -> Path:
    scene_id = base_path.name[: -len("_base_clean.png")]
    base = np.array(Image.open(base_path).convert("RGB"), dtype=np.float32)
    H, W = base.shape[:2]

    walk_p = _resolve_layer(data_dir, scene_id, "walk")
    water_p = _resolve_layer(data_dir, scene_id, "water")
    depth_p = _resolve_layer(data_dir, scene_id, "depth16")
    meta_p = _resolve_layer(data_dir, scene_id, "meta")

    overlay = base.copy()
    walk_r = np.full((H, W), 255, dtype=np.uint8)
    water_r = np.zeros((H, W), dtype=np.uint8)

    if walk_p is not None:
        walk_r = np.array(Image.open(walk_p).convert("RGB"), dtype=np.uint8)[:, :, 0]
        walk_mask = walk_r >= walk_min_r
        overlay[walk_mask] = overlay[walk_mask] * 0.78 + np.array([50.0, 210.0, 95.0]) * 0.22

    if water_p is not None:
        water_r = np.array(Image.open(water_p).convert("RGB"), dtype=np.uint8)[:, :, 0]
        water_mask = water_r >= water_min_r
        overlay[water_mask] = overlay[water_mask] * 0.70 + np.array([40.0, 145.0, 255.0]) * 0.30

        overlap = water_mask & (walk_r >= 128)
        overlay[overlap] = np.array([255.0, 35.0, 50.0])

    if depth_p is not None:
        im_d = np.array(Image.open(depth_p).convert("RGBA"), dtype=np.uint8)
        occ_d = im_d[:, :, 0].astype(np.int32) * 256 + im_d[:, :, 2].astype(np.int32)
        active = (im_d[:, :, 3] > 127) & (occ_d > 0)
        solid = active & (im_d[:, :, 1] < 64)
        xray = active & (im_d[:, :, 1] >= 64)
        overlay[solid] = overlay[solid] * 0.62 + np.array([225.0, 70.0, 215.0]) * 0.38
        overlay[xray] = overlay[xray] * 0.65 + np.array([65.0, 230.0, 215.0]) * 0.35

        traps = find_depth16_traps(im_d, walk_r >= walk_min_r)
        overlay[traps["mask"]] = np.array([255.0, 50.0, 50.0])

    vis = Image.fromarray(np.clip(overlay, 0, 255).astype(np.uint8)).resize(
        (W * scale, H * scale), Image.Resampling.NEAREST
    )
    draw = ImageDraw.Draw(vis)

    if meta_p is not None:
        meta = json.loads(meta_p.read_text(encoding="utf-8"))
        for label, fx, fy in collect_meta_anchors(meta):
            px, py = int(round(fx)), int(round(fy))
            ok = (0 <= px < W and 0 <= py < H) and walk_r[py, px] >= anchor_min_r and water_r[py, px] < water_min_r
            col = (80, 255, 110) if ok else (255, 60, 60)
            sx, sy = px * scale, py * scale
            r = max(4, scale + 2)
            draw.ellipse((sx - r, sy - r, sx + r, sy + r), fill=col, outline=(10, 10, 10), width=2)
            tag = f"{label} ({px},{py})" + ("" if ok else " [BAD]")
            tw = len(tag) * 6 + 8
            bx = min(W * scale - tw - 4, sx + r + 4)
            by = max(4, sy - 8)
            draw.rectangle((bx, by, bx + tw, by + 14), fill=(16, 16, 22))
            draw.text((bx + 4, by + 2), tag, fill=col)

    # Legend bar in top-left corner
    legend = "X-RAY: Green=Walk | Blue=Water | Magenta=SolidOcc | Cyan=BayerXRay | Red=BUG"
    draw.rectangle((6, 6, 6 + len(legend) * 6 + 12, 24), fill=(14, 14, 20))
    draw.text((12, 9), legend, fill=(242, 236, 220))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    vis.save(out_path, "PNG")
    return out_path


def main() -> int:
    parser = argparse.ArgumentParser(description="Render bird's-eye X-Ray visual QA overlay for an Iso21 map.")
    parser.add_argument("--map-dir", type=Path, required=True)
    parser.add_argument("--data-dir", type=Path, required=True)
    parser.add_argument("--scene", type=str, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--scale", type=int, default=3)
    args = parser.parse_args()

    base_path = args.map_dir / f"{args.scene}_base_clean.png"
    if not base_path.is_file():
        print(f"[ERROR] Base map not found: {base_path}")
        return 1
    saved = render_xray(base_path, args.data_dir, args.out, scale=args.scale)
    print(f"[OK] Rendered X-Ray overlay -> {saved}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
