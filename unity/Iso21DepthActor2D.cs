#nullable enable
using UnityEngine;

namespace Iso21RPG
{
    /// <summary>
    /// Binds any 2D pixel actor / NPC / critter SpriteRenderer to the global 16-bit _Iso21DepthMap
    /// by pushing its top-down foot pixel depth (_ActorDepthPx) via MaterialPropertyBlock each LateUpdate.
    ///
    /// NOTE: Keep transform.localScale fixed at Vector3.one on FilterMode.Point pixel sprites;
    /// never apply fractional Sine scale breathing (causes nearest-neighbor scanline shimmer).
    /// </summary>
    [RequireComponent(typeof(SpriteRenderer))]
    public sealed class Iso21DepthActor2D : MonoBehaviour
    {
        private static readonly int PropActorDepthPx = Shader.PropertyToID("_ActorDepthPx");

        public Iso21MapStage2D? stage;
        [Tooltip("Vertical world-unit offset from transform.position to the character's foot contact point.")]
        public float footWorldOffsetY = 0f;

        private SpriteRenderer? _sr;
        private MaterialPropertyBlock? _mpb;

        private void Awake()
        {
            _sr = GetComponent<SpriteRenderer>();
            _mpb = new MaterialPropertyBlock();
        }

        private void LateUpdate()
        {
            if (stage == null || _sr == null || _mpb == null) return;
            Vector2 footWorld = new Vector2(transform.position.x, transform.position.y + footWorldOffsetY);
            Vector2 topDownPx = stage.WorldToTopDownPixel(footWorld);

            _sr.GetPropertyBlock(_mpb);
            _mpb.SetFloat(PropActorDepthPx, topDownPx.y);
            _sr.SetPropertyBlock(_mpb);
        }
    }
}
