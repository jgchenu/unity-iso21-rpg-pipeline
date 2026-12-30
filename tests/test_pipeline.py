#!/usr/bin/env python3
"""End-to-end self-test for unity-iso21-rpg-pipeline on a synthetic procedural map."""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from audit_iso21_maps import audit_scene
from generate_synthetic_demo import generate_demo
from render_placement_xray import render_xray
from repair_iso21_maps import repair_scene


def main() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        out_dir = Path(tmp)
        map_dir, data_dir = generate_demo(out_dir, "demo_canal", inject_bugs=True)
        base_path = map_dir / "demo_canal_base_clean.png"

        before = audit_scene(base_path, data_dir)
        assert before["walk_water_overlap_px"] > 0, f"Expected walk∩water bug, got {before}"
        assert (before["depth_overhang_px"] + before["depth_invisibility_trap_px"]) > 0, f"Expected depth16 trap, got {before}"
        assert len(before["bad_anchors"]) == 1, f"Expected 1 bad anchor, got {before}"

        xray_before = render_xray(base_path, data_dir, out_dir / "xray_before.png", scale=3)
        assert xray_before.is_file()

        fix = repair_scene(base_path, data_dir, dry_run=False)
        assert fix["walk_water_fixed_px"] > 0
        assert fix["depth_xray_converted_px"] > 0
        assert fix["anchors_snapped"] == 1

        after = audit_scene(base_path, data_dir)
        assert after["issues"] == [], f"Expected 0 issues after repair, got {after['issues']}"

        xray_after = render_xray(base_path, data_dir, out_dir / "xray_after.png", scale=3)
        assert xray_after.is_file()

        print(
            f"[PASS] Full synthetic QA loop verified! "
            f"Before issues={len(before['issues'])} -> Fixed(walk∩water={fix['walk_water_fixed_px']}px, "
            f"depth->XRay={fix['depth_xray_converted_px']}px, anchors={fix['anchors_snapped']}) -> After issues=0."
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
