Shader "Iso21RPG/URP2D/Iso21DepthOccluder2D"
{
    Properties
    {
        [PerRendererData] _MainTex ("Sprite Texture", 2D) = "white" {}
        _Color ("Tint", Color) = (1, 1, 1, 1)
        [PerRendererData] _ActorDepthPx ("Actor Foot Depth (Top-Down Pixels)", Float) = 0.0
        _XRayTint ("Canopy X-Ray Tint", Color) = (0.36, 0.86, 0.78, 1.0)
        _XRayTintStrength ("Canopy X-Ray Tint Strength", Range(0, 1)) = 0.48
        _MinReadabilityFloor ("Night Readability Floor", Range(0, 1)) = 0.42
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
            Name "Iso21DepthOccluder2DPass"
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
                float2 worldXY     : TEXCOORD1;
                half2  lightingUV  : TEXCOORD2;
            };

            TEXTURE2D(_MainTex);
            SAMPLER(sampler_MainTex);

            // Global 16-bit depth map & world-to-UV bounds (kept outside UnityPerMaterial
            // so Shader.SetGlobal* updates every actor in the scene immediately).
            TEXTURE2D(_Iso21DepthMap);
            SAMPLER(sampler_Iso21DepthMap);
            float  _Iso21DepthEnabled;
            float4 _Iso21MapBounds; // (minX, minY, invWorldW, invWorldH)
            float4 _Iso21MapGrid;   // (pixelW, pixelH, 0, 0)

            CBUFFER_START(UnityPerMaterial)
                half4 _Color;
                float _ActorDepthPx;
                half4 _XRayTint;
                half  _XRayTintStrength;
                half  _MinReadabilityFloor;
            CBUFFER_END

            Varyings vert(Attributes IN)
            {
                Varyings OUT;
                float3 posWS = TransformObjectToWorld(IN.positionOS.xyz);
                OUT.positionHCS = TransformWorldToHClip(posWS);
                OUT.uv = IN.uv;
                OUT.color = IN.color * _Color;
                OUT.worldXY = posWS.xy;
                float4 ndc = OUT.positionHCS * 0.5;
                OUT.lightingUV = half2((float2(ndc.x, ndc.y * _ProjectionParams.x) + ndc.w) / OUT.positionHCS.w);
                return OUT;
            }

            // Unity 6 URP 2D 16-bit Per-Pixel 2.5D Depth Occluder:
            // - Depth encoding (linear RGBA8, FilterMode.Point):
            //     A > 0.5  : active occluder pixel
            //     D        : R * 256 + B (top-down occluder baseline pixel Y)
            //     G < 0.25 : SOLID occluder (pillars, bridge parapets, walls -> hard discard)
            //     G >= 0.25: OVERHEAD canopy / roof eave (2x2 Bayer dithered X-Ray silhouette)
            // - Full URP 2D CombinedShapeLightShared lighting + soft highlight rolloff + night readability floor.
            half4 frag(Varyings IN) : SV_Target
            {
                half4 col = SAMPLE_TEXTURE2D(_MainTex, sampler_MainTex, IN.uv) * IN.color;
                if (col.a < 0.05h)
                {
                    discard;
                }

                bool isCanopyXRay = false;
                if (_Iso21DepthEnabled > 0.5)
                {
                    float2 mapUV = (IN.worldXY - _Iso21MapBounds.xy) * _Iso21MapBounds.zw;
                    if (mapUV.x >= 0.0 && mapUV.x <= 1.0 && mapUV.y >= 0.0 && mapUV.y <= 1.0)
                    {
                        float2 grid = max(float2(64.0, 64.0), _Iso21MapGrid.xy);
                        float2 pxF = floor(mapUV * grid);
                        float2 snappedUV = (pxF + 0.5) / grid;
                        half4 dSample = SAMPLE_TEXTURE2D(_Iso21DepthMap, sampler_Iso21DepthMap, snappedUV);
                        if (dSample.a > 0.5h)
                        {
                            float hi = floor(dSample.r * 255.0 + 0.5);
                            float lo = floor(dSample.b * 255.0 + 0.5);
                            float occD = hi * 256.0 + lo;
                            if (occD > _ActorDepthPx)
                            {
                                if (dSample.g < 0.25h)
                                {
                                    // Solid occluder: archway pillar, bridge railing, low wall
                                    discard;
                                }
                                // Overhead canopy / roof eave: crisp 2x2 checkerboard Bayer X-Ray silhouette
                                int2 ip = int2((int)pxF.x, (int)pxF.y);
                                if (((ip.x + ip.y) & 1) != 0)
                                {
                                    discard;
                                }
                                isCanopyXRay = true;
                            }
                        }
                    }
                }

                SurfaceData2D surfaceData;
                InputData2D inputData;
                InitializeSurfaceData(col.rgb, col.a, surfaceData);
                InitializeInputData(IN.uv, IN.lightingUV, inputData);
                half4 lit = CombinedShapeLightShared(surfaceData, inputData);

                // Readability floor clamp (keeps actors legible at night) + soft highlight knee
                half3 litRgb = max(lit.rgb, col.rgb * _MinReadabilityFloor);
                litRgb = litRgb / (1.0h + max(half3(0.0h, 0.0h, 0.0h), litRgb - 0.96h) * 0.75h);

                if (isCanopyXRay)
                {
                    litRgb = lerp(litRgb, _XRayTint.rgb, _XRayTintStrength);
                    col.a *= 0.86h;
                }

                return half4(saturate(litRgb), col.a);
            }
            ENDHLSL
        }
    }
}
