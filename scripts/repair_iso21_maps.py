#!/usr/bin/env python3
"""
Batch Auto-Healer for 4-layer 2:1 isometric pixel RPG maps (Unity 6 URP 2D).

Automatically repairs the top 3 production bugs that accumulate when scaling from 1 map to 100+ RPG maps:
  1. Eliminates `walk ∩ water` overlaps (clamps walkable R to blocked 96 wherever water.R >= 90).
  2. Converts misclassified SOLID (G < 64) depth16 overhang, floating signboard, and full-body invisibility
     traps into G=128 (`2x2` Bayer X-Ray silhouette) while preserving waist-high solid parapets & pillars.
  3. Snaps out-of-bounds, wet, or wall-embedded anchors in `{scene}_meta.(json|bytes)` to the nearest clean
     interior walkable pixel (`walk.R >= 152` and `water.R < 90`).

Usage:
  python scripts/repair_iso21_maps.py --map-dir ./maps --data-dir ./data [--scene demo_town] [--dry-run]
"""
from __future__ import annotations

import argparse
import io
import json
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

from audit_iso21_maps import _resolve_layer, find_depth16_traps


def save_png_lossless(arr: np.ndarray, path: Path) -> None:
    """Write an uncompressed lossless PNG (works for both .png and Unity .bytes targets)."""
    im = Image.fromarray(arr)
    buf = io.BytesIO()
    im.save(buf, format="PNG", optimize=False)
    path.write_bytes(buf.getvalue())


def find_nearest_clean_pixel(
    walk_r: np.ndarray,
    water_r: np.ndarray,
    px: float,
    py: float,
    min_walk: int = 152,
    water_min_r: int = 90,
) -> tuple[int, int]:
    """Snap a pixel coordinate to the nearest guaranteed-clean interior walkable pixel."""
    H, W = walk_r.shape
    cx = max(4, min(W - 5, int(round(px))))
    cy = max(4, min(H - 5, int(round(py))))
    if walk_r[cy, cx] >= min_walk and water_r[cy, cx] < water_min_r:
        return cx, cy

    good = (walk_r >= min_walk) & (water_r < water_min_r)
    if not np.any(good):
        good = (walk_r >= 136) & (water_r < water_min_r)
    if not np.any(good):
        return cx, cy

    ys, xs = np.where(good)
    margin_x = min(12, W // 10)
    margin_y = min(12, H // 10)
    interior = (xs >= margin_x) & (xs <= W - 1 - margin_x) & (ys >= margin_y) & (ys <= H - 1 - margin_y)
    if np.any(interior):
        ys, xs = ys[interior], xs[interior]

    d2 = (xs - cx) ** 2 + (ys - cy) ** 2
    best = int(np.argmin(d2))
    return int(xs[best]), int(ys[best])


def repair_scene(
    base_path: Path,
    data_dir: Path,
    dry_run: bool = False,
    walk_min_r: int = 134,
    water_min_r: int = 90,
    anchor_min_r: int = 140,
) -> dict[str, Any]:
    scene_id = base_path.name[: -len("_base_clean.png")]
    walk_p = _resolve_layer(data_dir, scene_id, "walk")
    water_p = _resolve_layer(data_dir, scene_id, "water")
    depth_p = _resolve_layer(data_dir, scene_id, "depth16")
    meta_p = _resolve_layer(data_dir, scene_id, "meta")

    report = {
        "scene_id": scene_id,
        "walk_water_fixed_px": 0,
        "depth_xray_converted_px": 0,
        "anchors_snapped": 0,
    }
    if walk_p is None or water_p is None or depth_p is None:
        return report

    im_w = np.array(Image.open(walk_p).convert("RGB"), dtype=np.uint8)
    im_wa = np.array(Image.open(water_p).convert("RGB"), dtype=np.uint8)
    im_d = np.array(Image.open(depth_p).convert("RGBA"), dtype=np.uint8)
    H, W = im_w.shape[:2]

    # 1. Remove walk ∩ water overlaps
    water_mask = im_wa[:, :, 0] >= water_min_r
    overlap = water_mask & (im_w[:, :, 0] >= 128)
    if np.any(overlap):
        report["walk_water_fixed_px"] = int(overlap.sum())
        im_w[overlap, 0] = 96
        if not dry_run:
            save_png_lossless(im_w, walk_p)

    walk_r = im_w[:, :, 0]
    water_r = im_wa[:, :, 0]
    walk_mask = walk_r >= walk_min_r

    # 2. Convert misclassified SOLID depth16 traps to G=128 (2x2 Bayer X-Ray)
    traps = find_depth16_traps(im_d, walk_mask)
    if traps["total_trap_px"] > 0:
        report["depth_xray_converted_px"] = traps["total_trap_px"]
        im_d[traps["mask"], 1] = 128
        if not dry_run:
            save_png_lossless(im_d, depth_p)

    # 3. Snap blocked/wet/out-of-bounds anchors inside meta JSON
    if meta_p is not None:
        meta = json.loads(meta_p.read_text(encoding="utf-8"))
        changed = False
        for k in ("spawnPx", "exitDoorPx"):
            arr = meta.get(k)
            if isinstance(arr, list) and len(arr) >= 2:
                px0, py0 = int(round(arr[0])), int(round(arr[1]))
                if not (0 <= px0 < W and 0 <= py0 < H) or walk_r[py0, px0] < anchor_min_r or water_r[py0, px0] >= water_min_r:
                    nx, ny = find_nearest_clean_pixel(walk_r, water_r, px0, py0)
                    if (nx, ny) != (px0, py0):
                        meta[k] = [nx, ny]
                        changed = True
                        report["anchors_snapped"] += 1

        for list_key in ("arrivalAnchors", "dynamicSpots", "actors", "interactables", "anchors"):
            items = meta.get(list_key)
            if isinstance(items, list):
                for item in items:
                    if isinstance(item, dict) and "px" in item and "py" in item:
                        px0, py0 = int(round(item["px"])), int(round(item["py"]))
                        if not (0 <= px0 < W and 0 <= py0 < H) or walk_r[py0, px0] < anchor_min_r or water_r[py0, px0] >= water_min_r:
                            nx, ny = find_nearest_clean_pixel(walk_r, water_r, px0, py0)
                            if (nx, ny) != (px0, py0):
                                item["px"] = nx
                                item["py"] = ny
                                changed = True
                                report["anchors_snapped"] += 1

        if changed and not dry_run:
            meta_p.write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Auto-repair walk/water/depth16/anchor bugs on Iso21 RPG maps.")
    parser.add_argument("--map-dir", type=Path, required=True)
    parser.add_argument("--data-dir", type=Path, required=True)
    parser.add_argument("--scene", type=str, default="", help="Optional single sceneId filter")
    parser.add_argument("--dry-run", action="store_true", help="Report fixes without modifying files")
    args = parser.parse_args()

    pattern = f"{args.scene}_base_clean.png" if args.scene else "*_base_clean.png"
    bases = sorted(args.map_dir.glob(pattern))
    if not bases:
        print(f"[ERROR] No *_base_clean.png found in {args.map_dir}")
        return 1

    totals = {"walk_water": 0, "depth_xray": 0, "anchors": 0}
    for b in bases:
        r = repair_scene(b, args.data_dir, dry_run=args.dry_run)
        totals["walk_water"] += r["walk_water_fixed_px"]
        totals["depth_xray"] += r["depth_xray_converted_px"]
        totals["anchors"] += r["anchors_snapped"]
        if any((r["walk_water_fixed_px"], r["depth_xray_converted_px"], r["anchors_snapped"])):
            mode = "DRY-RUN" if args.dry_run else "FIXED"
            print(
                f"[{mode}] {r['scene_id']}: walk∩water={r['walk_water_fixed_px']}px, "
                f"depth->XRay={r['depth_xray_converted_px']}px, anchorsSnapped={r['anchors_snapped']}"
            )

    print(
        f"\nDone ({len(bases)} maps): walk∩water={totals['walk_water']}px, "
        f"depth->XRay={totals['depth_xray']}px, anchorsSnapped={totals['anchors']}."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
