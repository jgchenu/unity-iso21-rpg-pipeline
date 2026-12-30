---
name: unity-iso21-rpg-pipeline
description: Turn static 2:1 isometric pixel-art maps into playable, bug-free Unity 6 URP 2D RPG scenes at scale (1 to 100+ maps). Covers the 4-layer data contract (base_clean, water, walk SDF, 16-bit depth16), Unity 6 URP 2D shaders (7 FPS stepped 2:1 pixel water + 2x2 Bayer X-Ray canopy occlusion with 2D lighting), linear-PNG byte loading, automated batch auditing/healing of walk-on-water overlaps, full-body depth16 invisibility traps, wet/blocked anchors, and bird's-eye X-Ray placement QA.
---

# Unity 6 2:1 Isometric Pixel RPG Pipeline (`unity-iso21-rpg-pipeline`)

Use this skill whenever you need to wire one or more static 2:1 isometric pixel-art maps into **Unity 6 URP 2D**, animate stepped pixel water with 2D lighting, enforce pixel-accurate 2.5D depth occlusion (solid walls/railings + `2x2` Bayer X-Ray canopies), or batch-audit and auto-heal collisions, occluders, and NPC/door coordinates across dozens or hundreds of RPG scenes.

> **Upstream Ecosystem**: For generating crisp true-pixel 2:1 static scenes and initial layer masks, start from Cayden's open-source skills [`nb3-pixel-scene-craft`](https://github.com/cayden970207/nb3-pixel-scene-craft) and [`pixel-water-and-25d-layers`](https://github.com/cayden970207/pixel-water-and-25d-layers). This skill picks up immediately downstream for **Unity 6 URP 2D integration and 100+ map production QA**.

---

## 1. Non-Negotiable Unity 6 Pure-2D Pixel Rendering Rules

1. **URP 2D Renderer + Orthographic Camera Only**: Never mix 3D perspective cameras, 3D colliders, or bilinear filtering with pixel-art maps.
2. **Exact Pixel Grid (`PPU = 32`, `W % 32 == 0`, `H % 32 == 0`)**:
   - Base map texture (`*_base_clean.png`): `FilterMode.Point`, `Compression = None (Uncompressed)`, `mipmapEnabled = false`, `Pixels Per Unit = 32`.
   - `PixelPerfectCamera`: lock `m_FilterMode: 1` (`Point`, integer scaling). Never use `RetroAA` or non-integer stretch fill.
3. **Zero Fractional Scale Breathing**: Never animate `transform.localScale` with a floating-point sine wave on `FilterMode.Point` pixel sprites — it triggers nearest-neighbor scanline shimmer. Keep `localScale = Vector3.one` and animate via discrete pixel frames.
4. **Lossless Linear `.bytes` Data Layers**: Store `_water`, `_walk`, and `_depth16` PNGs with the `.bytes` extension and load them via `new Texture2D(2, 2, TextureFormat.RGBA32, mipChain: false, linear: true)` + `FilterMode.Point`. Standard Unity texture import applies sRGB gamma or block compression that corrupts 16-bit depth values.
5. **Single Global Depth-Owner Token**: Because `Iso21DepthOccluder2D.shader` reads global `_Iso21DepthMap` / `_Iso21DepthEnabled`, track `_activeGlobalDepthOwner` in `Iso21MapStage2D.cs` so a delayed `OnDestroy()` from a previous map never disables occlusion on a newly loaded map.

---

## 2. The 4-Layer Data Contract

For every scene `{sceneId}`:

| Layer | Path Convention | Channel Encoding |
| :--- | :--- | :--- |
| **Base Art** | `Resources/Map/Iso21/{sceneId}_base_clean.png` | Crisp 1:1 true-pixel RGB/RGBA art (`W % 32 == 0 && H % 32 == 0`). Dry pixels remain 100% unmodified (`dry_diff == 0`). |
| **Water** | `Resources/Data/Iso21/{sceneId}_water.bytes` | Lossless PNG bytes. `R >= 90` (`0.35` normalized) = water pixel; `G` = encoded shore SDF; `B` = obstacle distance (boats, piers, lily pads). |
| **Walk SDF** | `Resources/Data/Iso21/{sceneId}_walk.bytes` | Lossless PNG bytes. `R >= 134` = walkable; `R >= 152` = clean interior anchor zone; `R <= 96` = blocked. Drives smooth 2:1 diagonal wall sliding. |
| **Depth16** | `Resources/Data/Iso21/{sceneId}_depth16.bytes` | Lossless RGBA PNG bytes. `A > 127` = active occluder; `D = R * 256 + B` = top-down baseline pixel `Y`; `G < 64` = **SOLID** (`discard`, e.g. bridge parapets, archway pillars); `G >= 64` (convention `128`) = **2×2 Bayer X-Ray** (canopies, overhanging roof eaves). |
| **Meta** *(optional)* | `Resources/Data/Iso21/{sceneId}_meta.bytes` | UTF-8 JSON containing `spawnPx`, `exitDoorPx`, `arrivalAnchors`, `dynamicSpots`, `actors`, `interactables`. |

---

## 3. Production Workflow (Single Map or 100+ Maps)

### Step 1: Wire Unity 6 URP 2D Shaders & Runtime
1. Copy `shaders/Iso21SteppedWater2D.shader` and `shaders/Iso21DepthOccluder2D.shader` into your Unity 6 URP 2D project.
2. Attach `unity/Iso21MapStage2D.cs` to your map root GameObject (loads `_base_clean` + linear `.bytes` data layers and binds global depth uniforms).
3. Assign a material using `Iso21RPG/URP2D/Iso21DepthOccluder2D` and attach `unity/Iso21DepthActor2D.cs` to every player, NPC, and critter `SpriteRenderer`.
4. Drive character movement through `stage.ResolveSlideMovement(pos, delta)` so players glide cleanly along 2:1 isometric street edges without getting snagged on jagged stair-step colliders.

### Step 2: Run Automated Batch Audit
Always run the batch auditor before committing new or modified maps:
```bash
python scripts/audit_iso21_maps.py \
  --map-dir path/to/Resources/Map/Iso21 \
  --data-dir path/to/Resources/Data/Iso21 \
  --strict \
  --json-out map_audit_report.json
```
This automatically detects:
- Non-32px-aligned maps or mismatched layer dimensions;
- `walk ∩ water` overlaps (characters walking on water);
- Three critical `depth16` SOLID bugs:
  1. **Overhang trap**: SOLID pixel whose baseline `occD` lands on walkable road;
  2. **Floating signboard trap**: `>= 3px` vertical gap between pixel `y` and its baseline `occD`;
  3. **Full-body invisibility trap**: tall SOLID column covering `>= 4px` of a character's head slice `[fy-33..fy-22]` while standing on a walkable pixel;
- Blocked, wet, or out-of-bounds spawns, exits, and NPC anchors.

### Step 3: Auto-Heal Batch Defects
Fix all detected layer overlaps, misclassified depth16 traps, and wet/blocked anchors non-destructively:
```bash
python scripts/repair_iso21_maps.py \
  --map-dir path/to/Resources/Map/Iso21 \
  --data-dir path/to/Resources/Data/Iso21
```
Re-run `audit_iso21_maps.py --strict` and verify `0` failed maps.

### Step 4: Visual Bird's-Eye X-Ray Sign-Off
Never ship a map on numeric checks alone. Render an X-Ray overlay and inspect it visually:
```bash
python scripts/render_placement_xray.py \
  --map-dir path/to/Resources/Map/Iso21 \
  --data-dir path/to/Resources/Data/Iso21 \
  --scene your_scene_id \
  --out xray_your_scene_id.png
```
Verify:
- Zero bright-red bug pixels remain;
- Bridge parapets & archway bases show **Magenta** (solid occlusion);
- Tree canopies & overhanging eaves show **Cyan** (`2x2` Bayer X-Ray);
- All spawn/door/NPC markers show **Green** on clean walkways.

---

## 4. Credits & References
- **Cayden (`@Cayden970207`)** — [`nb3-pixel-scene-craft`](https://github.com/cayden970207/nb3-pixel-scene-craft) & [`pixel-water-and-25d-layers`](https://github.com/cayden970207/pixel-water-and-25d-layers) (upstream 2:1 true-pixel generation & 4-layer data representation).
- **Noah Duck (`@noahduck283`)** — [Game Design Map](https://gamedesignmap.com/) (cool-hue indigo shadow floor principle adapted for the night grading pass).
