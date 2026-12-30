Shader "Iso21RPG/URP2D/Iso21SteppedWater2D"
{
    Properties
    {
        [PerRendererData] _MainTex ("Base Clean Iso21 Map", 2D) = "white" {}
        _Color ("Base Tint", Color) = (1, 1, 1, 1)
        _WaterMap ("Water Data Map (R=type, G=shoreSDF, B=obsD)", 2D) = "black" {}
        _TexelGrid ("Logical Map Pixel Grid (WxH)", Vector) = (1024, 576, 0, 0)
        _WaterStepFps ("Stepped Water FPS", Range(2, 15)) = 7.0
        _NightWeight ("Night Weight", Range(0, 1)) = 0.0
        _RainMood ("Rain Mood", Range(0, 1)) = 0.0
        _SunbeamWeight ("Sunbeam Weight", Range(0, 1)) = 0.0
        _VignetteStrength ("Edge Framing Vignette", Range(0, 0.45)) = 0.14
    }

    SubShader
    {
        Tags
        {
            "Queue" = "Transparent"
            "RenderType" = "Transparent"
            "RenderPipeline" = "UniversalPipeline"
            "CanUseSpriteAtlas" = "True"
        }

        Blend SrcAlpha OneMinusSrcAlpha
        Cull Off
        ZWrite Off

        Pass
        {
            Name "Iso21SteppedWater2DPass"
            Tags { "LightMode" = "Universal2D" }

            HLSLPROGRAM
            #pragma vertex vert
            #pragma fragment frag
            #include "Packages/com.unity.render-pipelines.universal/Shaders/2D/Include/Core2D.hlsl"
            #include_with_pragmas "Packages/com.unity.render-pipelines.universal/Shaders/2D/Include/ShapeLightShared.hlsl"
            #include "Packages/com.unity.render-pipelines.universal/Shaders/2D/Include/CombinedShapeLightShared.hlsl"

            struct Attributes
            {
                float4 positionOS : POSITION;
                float4 color      : COLOR;
                float2 uv         : TEXCOORD0;
            };

            struct Varyings
            {
                float4 positionHCS : SV_POSITION;
                half4  color       : COLOR;
                float2 uv          : TEXCOORD0;
                half2  lightingUV  : TEXCOORD1;
            };

            TEXTURE2D(_MainTex);
            SAMPLER(sampler_MainTex);
            TEXTURE2D(_WaterMap);
            SAMPLER(sampler_WaterMap);

            CBUFFER_START(UnityPerMaterial)
                half4  _Color;
                float4 _TexelGrid;
                float  _WaterStepFps;
                half   _NightWeight;
                half   _RainMood;
                half   _SunbeamWeight;
                half   _VignetteStrength;
            CBUFFER_END

            float Bayer2(int2 ip)
            {
                int ix = ip.x & 1;
                int iy = ip.y & 1;
                if (iy == 0) return (ix == 0) ? 0.0 : 0.5;
                return (ix == 0) ? 0.75 : 0.25;
            }

            Varyings vert(Attributes IN)
            {
                Varyings OUT;
                float3 posWS = TransformObjectToWorld(IN.positionOS.xyz);
                OUT.positionHCS = TransformWorldToHClip(posWS);
                OUT.uv = IN.uv;
                OUT.color = IN.color * _Color;
                float4 ndc = OUT.positionHCS * 0.5;
                OUT.lightingUV = half2((float2(ndc.x, ndc.y * _ProjectionParams.x) + ndc.w) / OUT.positionHCS.w);
                return OUT;
            }

            // Unity 6 URP 2D Stepped 2:1 Isometric Pixel Water + 2D Lighting Shader:
            // 1. Snaps every sample to the exact logical pixel grid (zero sub-pixel shimmer / zero dry-ground distortion).
            // 2. Animates only water pixels (water.r >= 0.35) at stepped FPS (default 7 FPS) along the 2:1 iso axis,
            //    with 2x2 Bayer shore/obstacle foam and upward-sampled warm-light/foliage reflections.
            // 3. Integrates URP 2D CombinedShapeLightShared + cool indigo shadow floor + warm emissive protection.
            half4 frag(Varyings IN) : SV_Target
            {
                float2 grid = max(float2(64.0, 64.0), _TexelGrid.xy);
                float2 pxF = floor(IN.uv * grid);
                float2 snappedUV = (pxF + 0.5) / grid;

                half4 baseCol = SAMPLE_TEXTURE2D(_MainTex, sampler_MainTex, snappedUV) * IN.color;
                if (baseCol.a < 0.01h)
                {
                    return baseCol;
                }

                int2 ip = int2((int)pxF.x, (int)pxF.y);
                float bayer = Bayer2(ip);

                half4 wData = SAMPLE_TEXTURE2D(_WaterMap, sampler_WaterMap, snappedUV);
                half3 albedo = baseCol.rgb;
                half waterWarmReflect = 0.0h;

                if (wData.r >= 0.35h)
                {
                    float fps = max(2.0, _WaterStepFps);
                    float tStep = floor(_Time.y * fps) / fps;
                    float shoreD = (wData.g * 255.0 - 64.0) * 0.5;
                    float obsD   = (wData.b * 255.0) * 0.25;

                    float pyTop = grid.y - 1.0 - pxF.y;
                    // Align ripples to 2:1 isometric axes
                    float u = pxF.x * 0.8944 - pyTop * 0.4472;
                    float v = pxF.x * 0.4472 + pyTop * 0.8944;

                    float edgeMod = sin(u * 0.24 + tStep * 2.4) * cos(v * 0.18 - tStep * 1.6);
                    float wave1 = sin(u * 0.16 - tStep * 3.1 + sin(v * 0.22) * 1.4);
                    float wave2 = cos(u * 0.09 + v * 0.31 - tStep * 2.2);

                    // Stepped upward reflection sampling (warm lanterns/windows + shoreline foliage)
                    float wobbleX = floor(sin(pyTop * 0.35 + tStep * 4.2) * 1.65 + 0.5);
                    float2 refUV1 = (clamp(pxF + float2(wobbleX, 14.0), float2(0.0, 0.0), grid - 1.0) + 0.5) / grid;
                    float2 refUV2 = (clamp(pxF + float2(-wobbleX, 26.0), float2(0.0, 0.0), grid - 1.0) + 0.5) / grid;
                    float2 refUV3 = (clamp(pxF + float2(wobbleX * 0.5, 40.0), float2(0.0, 0.0), grid - 1.0) + 0.5) / grid;

                    half3 r1 = SAMPLE_TEXTURE2D(_MainTex, sampler_MainTex, refUV1).rgb;
                    half3 r2 = SAMPLE_TEXTURE2D(_MainTex, sampler_MainTex, refUV2).rgb;
                    half3 r3 = SAMPLE_TEXTURE2D(_MainTex, sampler_MainTex, refUV3).rgb;

                    half w1m = saturate((r1.r - r1.b - 0.30h) * 3.2h) * saturate((r1.r - 0.60h) * 3.0h);
                    half w2m = saturate((r2.r - r2.b - 0.30h) * 3.2h) * saturate((r2.r - 0.60h) * 3.0h) * 0.85h;
                    half w3m = saturate((r3.r - r3.b - 0.30h) * 3.2h) * saturate((r3.r - 0.60h) * 3.0h) * 0.60h;
                    half lanternRef = max(w1m, max(w2m, w3m));

                    float rippleGate = step(0.16 + bayer * 0.42, wave1 * 0.5 + 0.5);
                    if (lanternRef > 0.08h && rippleGate > 0.5)
                    {
                        half3 refWarmCol = lerp(half3(0.96h, 0.52h, 0.24h), half3(1.00h, 0.78h, 0.34h), _NightWeight);
                        half refStrength = lerp(0.34h, 0.78h, max(_NightWeight, _RainMood * 0.55h)) * lanternRef;
                        albedo = lerp(albedo, refWarmCol, refStrength);
                        waterWarmReflect = refStrength;
                    }
                    else
                    {
                        half pinkHint = saturate((r2.r - r2.g - 0.14h) * 3.0h) * saturate((r2.b - 0.42h) * 2.5h);
                        half greenHint = saturate((r1.g - r1.r - 0.08h) * 3.5h) * saturate((r1.g - r1.b - 0.06h) * 3.5h);
                        if (pinkHint > 0.15h && bayer < 0.5 && shoreD < 18.0)
                        {
                            albedo = lerp(albedo, r2, 0.16h * pinkHint);
                        }
                        else if (greenHint > 0.18h && bayer >= 0.5 && shoreD < 14.0)
                        {
                            albedo = lerp(albedo, r1 * 0.85h, 0.14h * greenHint);
                        }
                    }

                    // Shore & obstacle Bayer foam + stepped crest/trough highlights
                    if ((shoreD < 2.2 || obsD < 2.0) && edgeMod > 0.28 && bayer < 0.6)
                    {
                        half3 foamCol = lerp(half3(0.776h, 0.910h, 0.886h), half3(0.95h, 0.78h, 0.48h), _NightWeight * 0.45h);
                        albedo = lerp(albedo, foamCol, 0.48h);
                    }
                    else if (shoreD >= 2.0 && (wave1 * 0.6 + wave2 * 0.4) > 0.72 + bayer * 0.16)
                    {
                        half3 hiBoost = lerp(half3(0.086h, 0.118h, 0.102h), half3(0.16h, 0.11h, 0.05h), _NightWeight * 0.65h);
                        albedo = saturate(albedo + hiBoost);
                    }
                    else if (shoreD >= 2.5 && (wave1 * 0.55 - wave2 * 0.45) < -0.74 - bayer * 0.12)
                    {
                        albedo = saturate(albedo - half3(0.039h, 0.047h, 0.031h));
                    }
                }

                // Real-time URP 2D lighting + soft highlight rolloff
                SurfaceData2D surfaceData;
                InputData2D inputData;
                InitializeSurfaceData(albedo, baseCol.a, surfaceData);
                InitializeInputData(snappedUV, IN.lightingUV, inputData);
                half4 litOut = CombinedShapeLightShared(surfaceData, inputData);
                half3 litRgb = litOut.rgb;
                litRgb = litRgb / (1.0h + max(half3(0.0h, 0.0h, 0.0h), litRgb - 0.88h) * 0.95h);

                // Cool-hue indigo shadow floor at night (prevents crushed muddy black shadows)
                if (_NightWeight > 0.01h)
                {
                    half nLuma = dot(litRgb, half3(0.299h, 0.587h, 0.114h));
                    half shadowMask = saturate((0.38h - nLuma) * 3.0h) * _NightWeight;
                    half3 indigoFloor = lerp(half3(0.118h, 0.169h, 0.271h), half3(0.239h, 0.431h, 0.620h), saturate(nLuma * 2.4h));
                    litRgb = lerp(litRgb, max(litRgb * half3(0.84h, 0.94h, 1.12h), indigoFloor * (0.48h + nLuma * 1.15h)), shadowMask * 0.42h);
                }

                // Subtle 2:1 diagonal sunbeam bands
                if (_SunbeamWeight > 0.01h)
                {
                    float diagCoord = pxF.x * 0.0115 + pxF.y * 0.0230;
                    float beamWave = sin(diagCoord * 3.14159 - 0.65) * 0.5 + 0.5;
                    float beamStep = smoothstep(0.42, 0.88, beamWave);
                    half bDither = (beamStep > bayer * 0.32 + 0.34) ? 1.0h : 0.0h;
                    half sunMix = _SunbeamWeight * (beamStep * 0.65h + bDither * 0.35h);
                    litRgb *= lerp(half3(0.978h, 0.990h, 1.012h), half3(1.035h, 1.022h, 0.992h), sunMix);
                }

                // Subtle cool rain mood grading
                if (_RainMood > 0.01h)
                {
                    half luma = dot(litRgb, half3(0.299h, 0.587h, 0.114h));
                    half3 rainGraded = lerp(half3(luma, luma, luma), litRgb, 0.86h) * half3(0.84h, 0.92h, 1.01h);
                    litRgb = lerp(litRgb, rainGraded, _RainMood);
                }

                // Warm lantern/window emissive preservation
                half redExcess = baseCol.r - baseCol.b;
                half greenMid = smoothstep(0.14h, 0.36h, baseCol.g);
                half warmEmissive = saturate((redExcess - 0.30h) * 3.0h) * saturate((baseCol.r - 0.60h) * 3.2h) * greenMid;
                half emStrength = max(warmEmissive * lerp(0.28h, 1.00h, max(_NightWeight, _RainMood * 0.72h)), waterWarmReflect * 0.85h);
                if (emStrength > 0.01h)
                {
                    half3 glowTarget = max(litRgb, baseCol.rgb * half3(1.22h, 1.08h, 0.86h));
                    if (waterWarmReflect > 0.01h)
                    {
                        glowTarget = max(glowTarget, albedo * half3(1.16h, 1.04h, 0.84h));
                    }
                    litRgb = lerp(litRgb, glowTarget, saturate(emStrength));
                }

                // Gentle framing vignette
                if (_VignetteStrength > 0.005h)
                {
                    float2 centered = (float2)IN.lightingUV - float2(0.5, 0.5);
                    float dist2 = dot(centered * float2(1.05, 1.18), centered * float2(1.05, 1.18));
                    half vig = saturate((half)((dist2 - 0.16) * 2.1)) * _VignetteStrength;
                    half3 vigTint = lerp(half3(0.82h, 0.86h, 0.90h), half3(0.52h, 0.60h, 0.76h), max(_NightWeight, _RainMood * 0.65h));
                    litRgb = lerp(litRgb, litRgb * vigTint, vig);
                }

                return half4(saturate(litRgb), baseCol.a);
            }
            ENDHLSL
        }
    }
}
