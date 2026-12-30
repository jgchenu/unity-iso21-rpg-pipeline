# `unity-iso21-rpg-pipeline`

> **Turn static 2:1 isometric pixel-art maps into playable, bug-free Unity 6 URP 2D RPG scenes — from 1 map to 100+ maps.**  
> **把静态 2:1 等轴像素画一键落地成可玩的 Unity 6 URP 2D RPG 场景：4 层 2.5D 遮挡水波 + 百图自动排雷 + X 光坐标体检 Agent Skill。**

[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![Unity 6 URP 2D](https://img.shields.io/badge/Unity-6%20URP%202D-blue.svg)](#unity-6-urp-2d-integration)
[![Agent Skill Ready](https://img.shields.io/badge/Agent%20Skill-SKILL.md-orange.svg)](SKILL.md)

<p align="center">
  <img src="assets/hero_static_vs_unity6_live.jpg" alt="Static 2:1 Pixel Art to Live Unity 6 URP 2D RPG Scene" width="100%" />
</p>

> **Left**: Static 2:1 true-pixel base art (`PPU = 32`, `FilterMode.Point`).  
> **Right**: Live **Unity 6 URP 2D** scene powered by this pipeline — `7 FPS` stepped pixel water, real-time 2D lantern lighting, `16-bit` per-pixel 2.5D occlusion (solid parapets + `2×2` Bayer X-Ray canopies), and continuous 2:1 diagonal wall sliding.

---

## Visual Breakdown / 核心效果一览

### 1. The 4-Layer Pure-2D Data Contract (`base_clean` + `water` + `walk` + `depth16`)
<p align="center">
  <img src="assets/four_layer_breakdown.jpg" alt="4-Layer Pure-2D Data Contract Breakdown" width="100%" />
</p>

### 2. Automated 100+ Map X-Ray QA & One-Command Auto-Healer (Synthetic Demo)
<p align="center">
  <img src="assets/xray_before_after.jpg" alt="Automated X-Ray QA and One-Command Auto-Healer Before and After" width="100%" />
</p>

---

## Why I Built & Open-Sourced This / 为什么要开源这套技能？

While solo-developing a pure-2D 2:1 isometric pixel-art Wuxia RPG in **Unity 6** (currently **134 playable maps**), generating crisp static pixel art was only half the battle. The real production pain started when scaling from **1 demo map to 134 connected RPG scenes in Unity 6**:

- Standard Unity texture imports silently corrupt 16-bit depth maps and walk SDFs via sRGB gamma and compression.
- Naive semi-transparent building fade-outs ruin crisp pixel art with "ghostly blurry roofs".
- Across 100+ maps, subtle bugs inevitably sneak in: actors walking on canal edges (`walk ∩ water`), tall occluders swallowing the player completely invisible, floating signboards, or NPCs/doors spawning inside walls or rivers.
- Switching maps in Unity can even trigger a classic race condition where a delayed `OnDestroy()` from the previous indoor scene wipes out `_Iso21DepthEnabled` for the newly loaded map!

Standing on the shoulders of **Cayden (`@Cayden970207`)**'s awesome open-source 2:1 pixel scene & water layering work (which targets generation + Godot 4 / Canvas2D), I extracted the **Unity 6 URP 2D runtime + 100+ map automated QA & healing pipeline** into this clean, game-agnostic, MIT-licensed open-source Agent Skill & toolkit.

> **中文简介**：在一人用 Unity 6 手搓纯 2D 真像素武侠 RPG（目前已落地 **134 张可玩 2:1 像素箱庭地图**）的过程中，我发现「画出好看的静态图」只是上半场，真正折磨人的是**把它无损接进 Unity 6 URP 2D、做出不糊边的 2.5D 遮挡与步进水波，并在上百张地图里杜绝踏水、吞人遮挡与 NPC 嵌墙/落水**。  
> 站在 **Cayden 凯登 (`@Cayden970207`)** 开源工作流的肩膀上，我把这套纯通用、零项目耦合的 **Unity 6 URP 2D Shader + 线性加载运行时 + 百图自动排雷与 X 光质检脚本** 整理为独立开源 Skill 回馈给独游社区！

---

## What's Inside / 仓库内容

```text
unity-iso21-rpg-pipeline/
├── SKILL.md                           # Drop-in Agent Skill (Antigravity / Claude Code / Codex)
├── shaders/
│   ├── Iso21SteppedWater2D.shader     # 7 FPS stepped 2:1 pixel water + shore/obstacle Bayer foam + reflections + URP 2D lighting + indigo night shadow floor
│   └── Iso21DepthOccluder2D.shader    # 16-bit per-pixel 2.5D depth occlusion (G=0 solid discard / G=128 2x2 Bayer X-Ray canopy) + URP 2D lighting
├── unity/
│   ├── Iso21MapStage2D.cs             # Lossless linear:true .bytes loader + global depth owner lock + smooth 2:1 diagonal SDF wall sliding
│   └── Iso21DepthActor2D.cs           # MaterialPropertyBlock foot-depth updater for players, NPCs & critters
├── scripts/
│   ├── audit_iso21_maps.py            # Batch QA auditor (PPU=32 alignment, walk∩water, 3 depth16 traps, wet/blocked anchors)
│   ├── repair_iso21_maps.py           # Automated batch healer (clamps walk∩water, converts traps to Bayer X-Ray, snaps bad anchors)
│   ├── render_placement_xray.py       # Bird's-eye X-Ray visual overlay renderer (highlights bugs in bright red at 3x nearest-neighbor)
│   └── generate_synthetic_demo.py     # Zero-asset procedural 160x96 test map generator (with --inject-bugs toggle)
└── tests/
    └── test_pipeline.py               # End-to-end automated verification (generate -> audit catches bugs -> repair -> re-audit 0 errors -> xray)
```

---

## 30-Second Quickstart (Try the QA & Auto-Healer Loop) / 30 秒本地跑通演示

Requirements: Python 3.10+, `pillow`, `numpy`.

```bash
pip install pillow numpy

# 1. Run the full automated self-test (synthetic procedural map with injected bugs)
python tests/test_pipeline.py

# 2. Or inspect the before/after X-Ray visual overlays yourself:
python scripts/generate_synthetic_demo.py --out-dir ./demo_output --inject-bugs
python scripts/audit_iso21_maps.py --map-dir ./demo_output/maps --data-dir ./demo_output/data
python scripts/render_placement_xray.py --map-dir ./demo_output/maps --data-dir ./demo_output/data --scene demo_canal --out ./demo_output/xray_before.png

python scripts/repair_iso21_maps.py --map-dir ./demo_output/maps --data-dir ./demo_output/data
python scripts/audit_iso21_maps.py --map-dir ./demo_output/maps --data-dir ./demo_output/data --strict
python scripts/render_placement_xray.py --map-dir ./demo_output/maps --data-dir ./demo_output/data --scene demo_canal --out ./demo_output/xray_after.png
```

---

## Install as an AI Coding Agent Skill / 安装为 Agent 技能

Copy this repository folder into your agent's skill directory so your AI assistant automatically follows the Unity 6 URP 2D 4-layer contract and runs QA audits on every new map:

- **Antigravity / Project-level**: `<your-repo>/.agents/skills/unity-iso21-rpg-pipeline/`
- **Claude Code / Global**: `~/.claude/skills/unity-iso21-rpg-pipeline/`

---

## Unity 6 URP 2D Integration / Unity 6 接入要点

1. Place your map base art at `Assets/Resources/Map/Iso21/{sceneId}_base_clean.png` (`FilterMode.Point`, `Compression = None`, `mipmapEnabled = false`, `PPU = 32`).
2. Place lossless PNG data layers with `.bytes` extension in `Assets/Resources/Data/Iso21/`:
   - `{sceneId}_water.bytes` (`R >= 90` water, `G` shore SDF, `B` obstacle distance)
   - `{sceneId}_walk.bytes` (`R >= 134` walkable SDF)
   - `{sceneId}_depth16.bytes` (`A > 127` active, `D = R*256 + B` baseline Y, `G=0` solid / `G=128` 2×2 Bayer X-Ray)
3. Copy `shaders/*.shader` and `unity/*.cs` into your Unity 6 URP 2D project.
4. Attach `Iso21MapStage2D` to your map object and `Iso21DepthActor2D` (with a material using `Iso21RPG/URP2D/Iso21DepthOccluder2D`) to every character `SpriteRenderer`.
5. Lock `PixelPerfectCamera` to `Point` filter (`m_FilterMode: 1`) and keep pixel sprites at integer `Vector3.one` scale (never fractional sine breathing!).

---

## Credits & Gratitude / 致谢与参考

This project stands on the shoulders of generous open-source creators and candid players:

1. **Cayden 凯登 (`@Cayden970207`)** — Author of [`nb3-pixel-scene-craft`](https://github.com/cayden970207/nb3-pixel-scene-craft), [`nb3-pixel-character-craft`](https://github.com/cayden970207/nb3-pixel-character-craft), and [`pixel-water-and-25d-layers`](https://github.com/cayden970207/pixel-water-and-25d-layers) ([original showcase post](https://x.com/Cayden970207/status/2133619534431232369)). His pioneering 5.25× Domino 2:1 true-pixel craft and 4-layer data representation directly inspired this Unity 6 downstream pipeline.
2. **Noah Duck / 诺鸭船长3 (`@noahduck283`)** — Creator of [Game Design Map](https://gamedesignmap.com/) ([visual analysis](https://x.com/noahduck283/status/2136790541153239046)). The cool-hue indigo night shadow floor in `Iso21SteppedWater2D.shader` draws directly from his color-value shadow lessons.
3. **tutu (`@tutuMochi`)** — For the sharp [anti-AI-slop design discipline](https://x.com/tutuMochi/status/2137183809544319305) that pushed me to build automated visual & quality gates instead of shipping half-baked assets.
4. **Players & Indie Devs in the Comments** — Thank you to everyone who roasted early clipping, blurry roofs, and rough devlogs so bluntly that I had to turn those lessons into automated QA scripts.

---

## Feedback & Roadmap / 欢迎交流与提 Issue

- Building a 2D pixel RPG in Unity 6 or Godot? Open an **Issue** or **PR** with the map/occlusion bug that hurts you most!
- Want to see our next open-source skills (e.g. **Game UI Anti-AI-Slop Red-Team Linter** or **Zero-Video 2D Pixel Stage Cutscene Director**)? Star the repo or drop a note on X: [@jerrychen365951](https://x.com/jerrychen365951) / YouTube: [@WuxiaIsekaiDev](https://www.youtube.com/@WuxiaIsekaiDev).
