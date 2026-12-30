#!/usr/bin/env python3
"""
Batch QA Auditor for 4-layer 2:1 isometric pixel RPG maps (Unity 6 URP 2D).

Checks every discovered map `{scene}_base_clean.png` + data layers (`_water`, `_walk`, `_depth16`, `_meta`) for:
  1. Dimension alignment (width % 32 == 0 and height % 32 == 0 for crisp PPU=32 pixel grids, exact layer shape match).
  2. Walk-on-water overlaps (`walk.R >= 128` intersecting `water.R >= 90`).
  3. Three production depth16 occluder traps on SOLID (G < 64) pixels:
     - Overhang/canopy whose baseline `occD` sits on walkable ground (`walk_mask[occD, x]`).
     - Floating/disconnected signboards (`>= 3px` empty vertical gap between pixel `y` and its baseline `occD`).
     - Full-body invisibility traps (tall solid column covering `>= 4px` of a walkable character's head zone `[fy-33..fy-22]`).
  4. Blocked, out-of-bounds, or water-trapped anchors in `{scene}_meta.(json|bytes)`.

Usage:
  python scripts/audit_iso21_maps.py --map-dir ./maps --data-dir ./data [--strict] [--json-out report.json]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image


def _resolve_layer(data_dir: Path, scene_id: str, suffix: str) -> Path | None:
    for ext in (".bytes", ".png", ".json"):
        cand = data_dir / f"{scene_id}_{suffix}{ext}"
        if cand.is_file():
            return cand
    return None


def find_depth16_traps(
    im_d: np.ndarray,
    walk_mask: np.ndarray,
    head_top_offset: int = 33,
    head_bot_offset: int = 22,
) -> dict[str, Any]:
    """Detect misclassified SOLID (G < 64) depth16 pixels that should be G=128 Bayer X-Ray."""
    H, W = walk_mask.shape
    occ_d = im_d[:, :, 0].astype(np.int32) * 256 + im_d[:, :, 2].astype(np.int32)
    active = (im_d[:, :, 3] > 127) & (occ_d > 0)
    solid = active & (im_d[:, :, 1] < 64)

    overhang_mask = np.zeros((H, W), dtype=bool)
    floating_mask = np.zeros((H, W), dtype=bool)
    invis_mask = np.zeros((H, W), dtype=bool)

    ys, xs = np.where(solid)
    for y, x in zip(ys, xs):
        od = min(H - 1, int(occ_d[y, x]))
        if od <= y:
            continue
        if walk_mask[od, x] and walk_mask[max(0, od - 1), x]:
            overhang_mask[y, x] = True
            continue
        if od > y + 5 and int((~active[y + 1 : od, x]).sum()) >= 3:
            floating_mask[y, x] = True

    already = overhang_mask | floating_mask
    fy_arr, fx_arr = np.where(walk_mask)
    for fy, fx in zip(fy_arr, fx_arr):
        y_head0 = max(0, fy - head_top_offset)
        y_head1 = max(0, fy - head_bot_offset)
        if y_head1 > y_head0:
            head_slice = (
                solid[y_head0 : y_head1 + 1, fx]
                & (~already[y_head0 : y_head1 + 1, fx])
                & (occ_d[y_head0 : y_head1 + 1, fx] > fy)
            )
            if int(head_slice.sum()) >= 4:
                y0 = max(0, fy - (head_top_offset + 5))
                span_mask = solid[y0 : fy + 1, fx] & (occ_d[y0 : fy + 1, fx] > fy)
                invis_mask[y0 : fy + 1, fx] |= span_mask

    combined = overhang_mask | floating_mask | invis_mask
    return {
        "overhang_px": int(overhang_mask.sum()),
        "floating_px": int(floating_mask.sum()),
        "invisibility_trap_px": int(invis_mask.sum()),
        "total_trap_px": int(combined.sum()),
        "mask": combined,
    }


def collect_meta_anchors(meta: dict[str, Any]) -> list[tuple[str, float, float]]:
    """Extract standard pixel anchors from a scene meta JSON dictionary."""
    anchors: list[tuple[str, float, float]] = []
    for k in ("spawnPx", "exitDoorPx"):
        arr = meta.get(k)
        if isinstance(arr, list) and len(arr) >= 2:
            anchors.append((k, float(arr[0]), float(arr[1])))
    for list_key in ("arrivalAnchors", "dynamicSpots", "actors", "interactables", "anchors"):
        items = meta.get(list_key)
        if isinstance(items, list):
            for idx, item in enumerate(items):
                if isinstance(item, dict) and "px" in item and "py" in item:
                    label = str(item.get("key") or item.get("nodeId") or item.get("id") or f"{list_key}[{idx}]")
                    anchors.append((f"{list_key}:{label}", float(item["px"]), float(item["py"])))
    return anchors


def audit_scene(
    base_path: Path,
    data_dir: Path,
    walk_min_r: int = 134,
    water_min_r: int = 90,
    anchor_min_r: int = 140,
) -> dict[str, Any]:
    scene_id = base_path.name[: -len("_base_clean.png")]
    issues: list[str] = []

    im_base = Image.open(base_path)
    W, H = im_base.size
    if W % 32 != 0 or H % 32 != 0:
        issues.append(f"Base dimensions {W}x{H} are not multiples of 32 (PPU=32 grid mismatch)")

    walk_p = _resolve_layer(data_dir, scene_id, "walk")
    water_p = _resolve_layer(data_dir, scene_id, "water")
    depth_p = _resolve_layer(data_dir, scene_id, "depth16")
    meta_p = _resolve_layer(data_dir, scene_id, "meta")

    stats: dict[str, Any] = {
        "scene_id": scene_id,
        "size": [W, H],
        "walk_water_overlap_px": 0,
        "depth_overhang_px": 0,
        "depth_floating_px": 0,
        "depth_invisibility_trap_px": 0,
        "bad_anchors": [],
        "issues": issues,
    }

    if walk_p is None or water_p is None or depth_p is None:
        missing = [n for n, p in (("walk", walk_p), ("water", water_p), ("depth16", depth_p)) if p is None]
        issues.append(f"Missing required data layers: {', '.join(missing)}")
        return stats

    im_w = np.array(Image.open(walk_p).convert("RGB"), dtype=np.uint8)
    im_wa = np.array(Image.open(water_p).convert("RGB"), dtype=np.uint8)
    im_d = np.array(Image.open(depth_p).convert("RGBA"), dtype=np.uint8)

    for lname, arr in (("walk", im_w), ("water", im_wa), ("depth16", im_d)):
        if (arr.shape[1], arr.shape[0]) != (W, H):
            issues.append(f"{lname} layer shape {arr.shape[1]}x{arr.shape[0]} != base {W}x{H}")

    if any("shape" in msg for msg in issues):
        return stats

    walk_r = im_w[:, :, 0]
    water_r = im_wa[:, :, 0]
    overlap = (water_r >= water_min_r) & (walk_r >= 128)
    overlap_cnt = int(overlap.sum())
    stats["walk_water_overlap_px"] = overlap_cnt
    if overlap_cnt > 0:
        issues.append(f"walk ∩ water overlap detected: {overlap_cnt} px (actors can walk on water)")

    walk_mask = walk_r >= walk_min_r
    traps = find_depth16_traps(im_d, walk_mask)
    stats["depth_overhang_px"] = traps["overhang_px"]
    stats["depth_floating_px"] = traps["floating_px"]
    stats["depth_invisibility_trap_px"] = traps["invisibility_trap_px"]
    if traps["total_trap_px"] > 0:
        issues.append(
            f"depth16 SOLID traps detected: {traps['total_trap_px']} px "
            f"(overhang={traps['overhang_px']}, floating={traps['floating_px']}, invisibility={traps['invisibility_trap_px']})"
        )

    if meta_p is not None:
        meta = json.loads(meta_p.read_text(encoding="utf-8"))
        for label, fx, fy in collect_meta_anchors(meta):
            px, py = int(round(fx)), int(round(fy))
            reason = None
            if not (0 <= px < W and 0 <= py < H):
                reason = f"out_of_bounds({px},{py})"
            elif water_r[py, px] >= water_min_r:
                reason = f"in_water({px},{py},waterR={int(water_r[py, px])})"
            elif walk_r[py, px] < anchor_min_r:
                reason = f"blocked({px},{py},walkR={int(walk_r[py, px])})"
            if reason:
                stats["bad_anchors"].append({"label": label, "px": px, "py": py, "reason": reason})
                issues.append(f"Bad anchor {label}: {reason}")

    return stats


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit 4-layer Iso21 RPG maps for Unity 6 URP 2D.")
    parser.add_argument("--map-dir", type=Path, required=True, help="Directory containing *_base_clean.png files")
    parser.add_argument("--data-dir", type=Path, required=True, help="Directory containing *_walk/water/depth16/meta files")
    parser.add_argument("--scene", type=str, default="", help="Optional single sceneId filter")
    parser.add_argument("--json-out", type=Path, default=None, help="Optional JSON report output path")
    parser.add_argument("--strict", action="store_true", help="Exit non-zero if any map reports issues")
    args = parser.parse_args()

    pattern = f"{args.scene}_base_clean.png" if args.scene else "*_base_clean.png"
    bases = sorted(args.map_dir.glob(pattern))
    if not bases:
        print(f"[ERROR] No *_base_clean.png files found in {args.map_dir}")
        return 1

    results = [audit_scene(b, args.data_dir) for b in bases]
    failed = [r for r in results if r["issues"]]

    for r in results:
        tag = "FAIL" if r["issues"] else "PASS"
        print(
            f"[{tag}] {r['scene_id']} ({r['size'][0]}x{r['size'][1]}): "
            f"walk∩water={r['walk_water_overlap_px']}px, "
            f"depthTraps={r['depth_overhang_px'] + r['depth_floating_px'] + r['depth_invisibility_trap_px']}px, "
            f"badAnchors={len(r['bad_anchors'])}"
        )
        for msg in r["issues"]:
            print(f"       - {msg}")

    summary = {
        "total_maps": len(results),
        "passed_maps": len(results) - len(failed),
        "failed_maps": len(failed),
        "results": results,
    }
    if args.json_out:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(f"\nSummary: {summary['passed_maps']}/{summary['total_maps']} maps passed cleanly.")
    return 1 if (args.strict and failed) else 0


if __name__ == "__main__":
    raise SystemExit(main())
