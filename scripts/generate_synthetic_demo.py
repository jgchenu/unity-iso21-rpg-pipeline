#!/usr/bin/env python3
"""
Generate a 100% synthetic, procedural 160x96 4-layer Iso21 test map (zero external game assets).

Optionally injects the 3 classic production bugs (`--inject-bugs`) so developers can verify
the full `audit -> repair -> re-audit -> xray` loop out of the box:
  1. Walk-on-water overlap along the canal bank.
  2. Misclassified SOLID depth16 overhang canopy & full-body invisibility trap.
  3. Wet NPC spawn anchor sitting inside the canal.

Usage:
  python scripts/generate_synthetic_demo.py --out-dir ./demo_output --inject-bugs
"""
from __future__ import annotations

import argparse
import io
import json
from pathlib import Path

import numpy as np
from PIL import Image


def _save_png(arr: np.ndarray, path: Path) -> None:
    buf = io.BytesIO()
    Image.fromarray(arr).save(buf, format="PNG", optimize=False)
    path.write_bytes(buf.getvalue())


def generate_demo(out_dir: Path, scene_id: str = "demo_canal", inject_bugs: bool = True) -> tuple[Path, Path]:
    map_dir = out_dir / "maps"
    data_dir = out_dir / "data"
    map_dir.mkdir(parents=True, exist_ok=True)
    data_dir.mkdir(parents=True, exist_ok=True)

    W, H = 160, 96  # Exact multiples of 32 (5x3 logical tiles @ PPU=32)

    # 1. Procedural base_clean.png: warm stone road, teal canal, wooden bridge, stone pillar, green canopy
    base = np.full((H, W, 3), [132, 126, 114], dtype=np.uint8)
    # Canal running horizontally across middle (y=46..72), crossed by a dry bridge at x=64..96
    water_region = np.zeros((H, W), dtype=bool)
    water_region[46:72, :] = True
    water_region[46:72, 64:96] = False
    base[water_region] = [34, 96, 108]
    # Bridge timber deck
    base[46:72, 64:96] = [156, 122, 86]
    # Warm lantern pixels on bridge edges (tests reflection sampling)
    base[44:48, 66:70] = [242, 118, 42]
    base[44:48, 90:94] = [242, 118, 42]
    # Waist-high bridge front parapet (y=68..72, x=64..96)
    base[68:72, 64:96] = [92, 88, 86]
    # Overhead tree canopy on upper road (y=12..34, x=26..48)
    base[12:34, 26:48] = [56, 124, 72]

    # 2. Water data map (R=water type >=90, G=shore SDF encoded, B=obstacle dist)
    water_arr = np.zeros((H, W, 3), dtype=np.uint8)
    water_arr[water_region, 0] = 180
    water_arr[water_region, 1] = 84
    water_arr[water_region, 2] = 120

    # 3. Walk SDF map (R >= 134 walkable, R=96 blocked)
    walk_arr = np.full((H, W, 3), 180, dtype=np.uint8)
    walk_arr[:8, :, 0] = 96
    walk_arr[H - 8 :, :, 0] = 96
    walk_arr[:, :8, 0] = 96
    walk_arr[:, W - 8 :, 0] = 96
    walk_arr[water_region, 0] = 96

    # 4. 16-bit depth16 map (D = R*256 + B, G=0 solid / G=128 Bayer X-Ray, A=255 active)
    depth_arr = np.zeros((H, W, 4), dtype=np.uint8)
    # Legitimate waist-high bridge parapet (baseline D = 73, solid G = 0)
    depth_arr[68:72, 64:96, 0] = 0
    depth_arr[68:72, 64:96, 1] = 0
    depth_arr[68:72, 64:96, 2] = 73
    depth_arr[68:72, 64:96, 3] = 255

    # Tree canopy overhanging walkable road (y=12..34, baseline D = 42 on road)
    canopy_g = 0 if inject_bugs else 128
    depth_arr[12:34, 26:48, 0] = 0
    depth_arr[12:34, 26:48, 1] = canopy_g
    depth_arr[12:34, 26:48, 2] = 42
    depth_arr[12:34, 26:48, 3] = 255

    if inject_bugs:
        # Inject walk ∩ water bug along canal shoreline
        walk_arr[46:50, 20:44, 0] = 180

    # 5. Scene meta anchors (inject one drowning NPC anchor in the canal if inject_bugs=True)
    meta = {
        "sceneId": scene_id,
        "width": W,
        "height": H,
        "spawnPx": [80, 32],
        "exitDoorPx": [80, 82],
        "actors": [
            {"id": "npc_bridge_guard", "px": 80, "py": 58},
            {"id": "npc_drowning_bug", "px": 30, "py": 58} if inject_bugs else {"id": "npc_shore_merchant", "px": 30, "py": 40},
        ],
    }

    _save_png(base, map_dir / f"{scene_id}_base_clean.png")
    _save_png(water_arr, data_dir / f"{scene_id}_water.bytes")
    _save_png(walk_arr, data_dir / f"{scene_id}_walk.bytes")
    _save_png(depth_arr, data_dir / f"{scene_id}_depth16.bytes")
    (data_dir / f"{scene_id}_meta.bytes").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    return map_dir, data_dir


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate a synthetic 4-layer Iso21 RPG test map.")
    parser.add_argument("--out-dir", type=Path, default=Path("demo_output"))
    parser.add_argument("--scene", type=str, default="demo_canal")
    parser.add_argument("--inject-bugs", action="store_true", help="Inject classic walk/depth/anchor bugs for QA testing")
    args = parser.parse_args()

    map_dir, data_dir = generate_demo(args.out_dir, args.scene, inject_bugs=args.inject_bugs)
    print(f"[OK] Generated synthetic scene '{args.scene}' in {map_dir} and {data_dir} (inject_bugs={args.inject_bugs})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
