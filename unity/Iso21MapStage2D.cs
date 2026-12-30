#nullable enable
using System;
using UnityEngine;

namespace Iso21RPG
{
    /// <summary>
    /// Minimal Unity 6 URP 2D runtime loader for a 4-layer 2:1 isometric pixel RPG map:
    ///   - Map/Iso21/{sceneId}_base_clean  (Sprite, FilterMode.Point, Uncompressed, PPU=32)
    ///   - Data/Iso21/{sceneId}_water.bytes   (PNG bytes loaded linear:true, FilterMode.Point)
    ///   - Data/Iso21/{sceneId}_walk.bytes    (PNG bytes loaded linear:true, R>=134 walkable SDF)
    ///   - Data/Iso21/{sceneId}_depth16.bytes (PNG bytes loaded linear:true, D=R*256+B, G=0 solid / G=128 Bayer X-Ray)
    ///
    /// Includes:
    ///   1. Single global depth-owner lock so delayed OnDestroy() from a previous map never disables the new map's depth occlusion.
    ///   2. Zero-compression linear PNG byte loading (prevents Unity sRGB/DXT artifacts corrupting 16-bit depth channels).
    ///   3. Continuous walk-SDF smooth diagonal wall sliding helper for 2:1 isometric roads.
    /// </summary>
    [DisallowMultipleComponent]
    public sealed class Iso21MapStage2D : MonoBehaviour
    {
        public const float DefaultPpu = 32f;
        public const byte WalkableMinR = 134;

        private static readonly int PropWaterMap = Shader.PropertyToID("_WaterMap");
        private static readonly int PropTexelGrid = Shader.PropertyToID("_TexelGrid");
        private static readonly int PropNightWeight = Shader.PropertyToID("_NightWeight");
        private static readonly int PropRainMood = Shader.PropertyToID("_RainMood");
        private static readonly int PropSunbeamWeight = Shader.PropertyToID("_SunbeamWeight");
        private static readonly int GlobalDepthMap = Shader.PropertyToID("_Iso21DepthMap");
        private static readonly int GlobalDepthEnabled = Shader.PropertyToID("_Iso21DepthEnabled");
        private static readonly int GlobalMapBounds = Shader.PropertyToID("_Iso21MapBounds");
        private static readonly int GlobalMapGrid = Shader.PropertyToID("_Iso21MapGrid");

        // Single global depth owner prevents delayed OnDestroy() from an unloading map
        // from clearing _Iso21DepthEnabled after a new map has already bound its depth texture.
        private static object? _activeGlobalDepthOwner;

        [Header("Scene Identity")]
        public string sceneId = "demo_town";
        public float pixelsPerUnit = DefaultPpu;

        [Header("Shaders (Assign or Load via Resources)")]
        public Shader? steppedWaterShader;

        [Header("Mood Controls")]
        [Range(0f, 1f)] public float nightWeight = 0f;
        [Range(0f, 1f)] public float rainMood = 0f;
        [Range(0f, 1f)] public float sunbeamWeight = 0.25f;

        public int PixelWidth { get; private set; }
        public int PixelHeight { get; private set; }
        public float WorldWidth => PixelWidth / pixelsPerUnit;
        public float WorldHeight => PixelHeight / pixelsPerUnit;
        public float MinWorldX => -WorldWidth * 0.5f;
        public float MinWorldY => -WorldHeight * 0.5f;

        private SpriteRenderer? _groundRenderer;
        private Material? _groundMaterial;
        private Texture2D? _waterTex;
        private Texture2D? _walkTex;
        private Texture2D? _depthTex;
        private Color32[]? _walkPixels;

        private void Start()
        {
            if (!string.IsNullOrWhiteSpace(sceneId))
            {
                LoadScene(sceneId);
            }
        }

        public bool LoadScene(string targetSceneId)
        {
            CleanupRuntimeTextures();
            sceneId = targetSceneId;

            Sprite? baseSprite = Resources.Load<Sprite>($"Map/Iso21/{sceneId}_base_clean");
            if (baseSprite == null || baseSprite.texture == null)
            {
                Debug.LogError($"[Iso21MapStage2D] Missing base sprite: Resources/Map/Iso21/{sceneId}_base_clean");
                return false;
            }

            PixelWidth = baseSprite.texture.width;
            PixelHeight = baseSprite.texture.height;

            _waterTex = LoadLinearPngBytes($"Data/Iso21/{sceneId}_water");
            _walkTex = LoadLinearPngBytes($"Data/Iso21/{sceneId}_walk");
            _depthTex = LoadLinearPngBytes($"Data/Iso21/{sceneId}_depth16");

            if (_walkTex != null)
            {
                _walkPixels = _walkTex.GetPixels32();
            }

            _groundRenderer = GetComponent<SpriteRenderer>();
            if (_groundRenderer == null)
            {
                _groundRenderer = gameObject.AddComponent<SpriteRenderer>();
            }
            _groundRenderer.sprite = baseSprite;

            Shader? waterShader = steppedWaterShader != null
                ? steppedWaterShader
                : Shader.Find("Iso21RPG/URP2D/Iso21SteppedWater2D");

            if (waterShader != null)
            {
                _groundMaterial = new Material(waterShader);
                if (_waterTex != null) _groundMaterial.SetTexture(PropWaterMap, _waterTex);
                _groundMaterial.SetVector(PropTexelGrid, new Vector4(PixelWidth, PixelHeight, 0f, 0f));
                ApplyMood(_groundMaterial);
                _groundRenderer.sharedMaterial = _groundMaterial;
            }

            BindGlobalDepthLayer();
            return true;
        }

        private void Update()
        {
            if (_groundMaterial != null)
            {
                ApplyMood(_groundMaterial);
            }
        }

        private void ApplyMood(Material mat)
        {
            mat.SetFloat(PropNightWeight, nightWeight);
            mat.SetFloat(PropRainMood, rainMood);
            mat.SetFloat(PropSunbeamWeight, sunbeamWeight);
        }

        private void BindGlobalDepthLayer()
        {
            _activeGlobalDepthOwner = this;
            if (_depthTex == null || PixelWidth <= 0 || PixelHeight <= 0)
            {
                Shader.SetGlobalFloat(GlobalDepthEnabled, 0f);
                return;
            }

            Shader.SetGlobalTexture(GlobalDepthMap, _depthTex);
            Shader.SetGlobalFloat(GlobalDepthEnabled, 1f);
            Shader.SetGlobalVector(
                GlobalMapBounds,
                new Vector4(MinWorldX, MinWorldY, 1f / WorldWidth, 1f / WorldHeight));
            Shader.SetGlobalVector(GlobalMapGrid, new Vector4(PixelWidth, PixelHeight, 0f, 0f));
        }

        /// <summary>
        /// Converts a Unity world position into top-down pixel coordinates (0..W-1, 0..H-1)
        /// matching the 16-bit depth16 encoding (D = R * 256 + B).
        /// </summary>
        public Vector2 WorldToTopDownPixel(Vector2 worldPos)
        {
            float px = (worldPos.x - MinWorldX) * pixelsPerUnit;
            float pyFromBottom = (worldPos.y - MinWorldY) * pixelsPerUnit;
            float pyTopDown = (PixelHeight - 1f) - pyFromBottom;
            return new Vector2(px, pyTopDown);
        }

        /// <summary>
        /// Tests whether a world position is walkable according to the continuous walk-SDF R channel.
        /// </summary>
        public bool IsWalkable(Vector2 worldPos, byte minWalkR = WalkableMinR)
        {
            if (_walkPixels == null || PixelWidth <= 0 || PixelHeight <= 0) return true;
            int px = Mathf.RoundToInt((worldPos.x - MinWorldX) * pixelsPerUnit);
            int pyBottom = Mathf.RoundToInt((worldPos.y - MinWorldY) * pixelsPerUnit);
            if (px < 0 || px >= PixelWidth || pyBottom < 0 || pyBottom >= PixelHeight) return false;
            return _walkPixels[pyBottom * PixelWidth + px].r >= minWalkR;
        }

        /// <summary>
        /// Smooth 2:1 isometric wall-sliding movement against the walk-SDF mask.
        /// Tries full step -> X-only -> Y-only -> 2:1 diagonal tangent slide.
        /// </summary>
        public Vector2 ResolveSlideMovement(Vector2 currentPos, Vector2 delta)
        {
            Vector2 target = currentPos + delta;
            if (IsWalkable(target)) return target;

            Vector2 tryX = new Vector2(currentPos.x + delta.x, currentPos.y);
            if (Mathf.Abs(delta.x) > 1e-4f && IsWalkable(tryX)) return tryX;

            Vector2 tryY = new Vector2(currentPos.x, currentPos.y + delta.y);
            if (Mathf.Abs(delta.y) > 1e-4f && IsWalkable(tryY)) return tryY;

            // 2:1 isometric diagonal slide along (+/-2, +/-1) road borders
            float mag = delta.magnitude;
            if (mag > 1e-4f)
            {
                Vector2[] isoDirs =
                {
                    new Vector2(2f, 1f).normalized,
                    new Vector2(2f, -1f).normalized,
                    new Vector2(-2f, 1f).normalized,
                    new Vector2(-2f, -1f).normalized,
                };
                Vector2 bestPos = currentPos;
                float bestDot = 0.15f;
                foreach (Vector2 dir in isoDirs)
                {
                    float alignment = Vector2.Dot(delta.normalized, dir);
                    if (alignment <= bestDot) continue;
                    Vector2 candidate = currentPos + dir * (mag * alignment);
                    if (IsWalkable(candidate))
                    {
                        bestDot = alignment;
                        bestPos = candidate;
                    }
                }
                return bestPos;
            }

            return currentPos;
        }

        private static Texture2D? LoadLinearPngBytes(string resourcePath)
        {
            TextAsset? asset = Resources.Load<TextAsset>(resourcePath);
            if (asset == null || asset.bytes == null || asset.bytes.Length == 0)
            {
                Debug.LogWarning($"[Iso21MapStage2D] Missing data bytes: Resources/{resourcePath}.bytes");
                return null;
            }

            // CRITICAL: linear = true prevents sRGB gamma curve from corrupting 16-bit depth/SDF values!
            var tex = new Texture2D(2, 2, TextureFormat.RGBA32, mipChain: false, linear: true);
            tex.filterMode = FilterMode.Point;
            tex.wrapMode = TextureWrapMode.Clamp;
            if (!tex.LoadImage(asset.bytes, markNonReadable: false))
            {
                Destroy(tex);
                return null;
            }
            return tex;
        }

        private void CleanupRuntimeTextures()
        {
            if (_waterTex != null) { Destroy(_waterTex); _waterTex = null; }
            if (_walkTex != null) { Destroy(_walkTex); _walkTex = null; }
            if (_depthTex != null) { Destroy(_depthTex); _depthTex = null; }
            if (_groundMaterial != null) { Destroy(_groundMaterial); _groundMaterial = null; }
            _walkPixels = null;
        }

        private void OnDestroy()
        {
            if (ReferenceEquals(_activeGlobalDepthOwner, this))
            {
                _activeGlobalDepthOwner = null;
                Shader.SetGlobalFloat(GlobalDepthEnabled, 0f);
            }
            CleanupRuntimeTextures();
        }
    }
}
