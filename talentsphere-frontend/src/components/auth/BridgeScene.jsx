import { useEffect, useRef } from 'react';
import { UserRound, BriefcaseBusiness, FileText } from 'lucide-react';

/**
 * "The Bridge" — an original CSS-3D architectural composition for the
 * AfriTech Bridge authentication experience.
 *
 * Concept: technology builds bridges to opportunity. A stylised suspension
 * bridge is drawn as layered SVG planes inside a perspective container.
 * Floating interface fragments (candidate, opportunity, documents) hover at
 * different depths while a light current travels along the deck.
 *
 * Performance & accessibility:
 * - Pure CSS transforms (GPU-composited); no canvas/WebGL, no new deps.
 * - Pointer parallax is throttled with rAF and only enabled for fine
 *   pointers; it is fully disabled under prefers-reduced-motion.
 * - Decorative: hidden from assistive technology.
 */
const BridgeScene = () => {
  const sceneRef = useRef(null);
  const rotateRef = useRef(null);
  const frameRef = useRef(0);

  useEffect(() => {
    const scene = sceneRef.current;
    const rotate = rotateRef.current;
    if (!scene || !rotate) return undefined;

    const reduced = window.matchMedia('(prefers-reduced-motion: reduce)');
    const finePointer = window.matchMedia('(pointer: fine)');
    if (reduced.matches || !finePointer.matches) return undefined;

    const BASE_RX = 11;
    const BASE_RY = -13;
    const RANGE_RX = 4;
    const RANGE_RY = 6;

    let pending = null;

    const apply = () => {
      frameRef.current = 0;
      if (!pending) return;
      const { nx, ny } = pending;
      pending = null;
      rotate.style.setProperty('--ax-rx', `${BASE_RX - ny * RANGE_RX}deg`);
      rotate.style.setProperty('--ax-ry', `${BASE_RY + nx * RANGE_RY}deg`);
    };

    const onMove = (event) => {
      const rect = scene.getBoundingClientRect();
      const nx = ((event.clientX - rect.left) / rect.width) * 2 - 1;
      const ny = ((event.clientY - rect.top) / rect.height) * 2 - 1;
      pending = {
        nx: Math.max(-1, Math.min(1, nx)),
        ny: Math.max(-1, Math.min(1, ny))
      };
      if (!frameRef.current) frameRef.current = window.requestAnimationFrame(apply);
    };

    const onLeave = () => {
      rotate.style.setProperty('--ax-rx', `${BASE_RX}deg`);
      rotate.style.setProperty('--ax-ry', `${BASE_RY}deg`);
    };

    scene.addEventListener('pointermove', onMove, { passive: true });
    scene.addEventListener('pointerleave', onLeave, { passive: true });

    return () => {
      scene.removeEventListener('pointermove', onMove);
      scene.removeEventListener('pointerleave', onLeave);
      if (frameRef.current) window.cancelAnimationFrame(frameRef.current);
    };
  }, []);

  return (
    <div className="authx-scene" ref={sceneRef} aria-hidden="true">
      <div className="authx-scene-sway">
        <div className="authx-scene-3d" ref={rotateRef}>
          {/* Far layer: echo arc + horizon, deep behind the bridge. */}
          <div className="authx-layer" style={{ '--z': '-80px' }}>
            <svg viewBox="0 0 600 400" fill="none">
              <path
                d="M-20 300 C 120 296 240 292 300 292 C 360 292 480 296 620 300"
                stroke="rgba(255,255,255,0.10)"
                strokeWidth="1"
              />
              <path
                d="M60 120 C 160 40 440 40 540 120"
                stroke="rgba(62,207,178,0.10)"
                strokeWidth="1.5"
                strokeDasharray="2 7"
              />
              <ellipse cx="300" cy="332" rx="250" ry="18" fill="rgba(4,12,28,0.55)" />
            </svg>
          </div>

          {/* Mid layer: the bridge itself. */}
          <div className="authx-layer" style={{ '--z': '0px' }}>
            <svg viewBox="0 0 600 400" fill="none">
              {/* Hangers (drawn first so the cables cover their ends). */}
              <g stroke="rgba(255,255,255,0.22)" strokeWidth="1.2">
                <path d="M96 176 V244" />
                <path d="M136 138 V244" />
                <path d="M226 148 V244" />
                <path d="M256 172 V244" />
                <path d="M286 186 V244" />
                <path d="M314 186 V244" />
                <path d="M344 172 V244" />
                <path d="M374 148 V244" />
                <path d="M464 138 V244" />
                <path d="M504 176 V244" />
              </g>

              {/* Towers: splayed legs with cross bracing. */}
              <g stroke="#2C5288" strokeWidth="7" strokeLinecap="round">
                <path d="M176 262 L189 96" />
                <path d="M204 262 L191 96" />
                <path d="M396 262 L409 96" />
                <path d="M424 262 L411 96" />
              </g>
              <g stroke="#24457A" strokeWidth="4" strokeLinecap="round">
                <path d="M181 200 H199" />
                <path d="M184 152 H196" />
                <path d="M401 200 H419" />
                <path d="M404 152 H416" />
              </g>
              {/* Tower caps in brand teal. */}
              <g fill="#3ECFB2">
                <rect x="184" y="88" width="12" height="7" rx="2.5" />
                <rect x="404" y="88" width="12" height="7" rx="2.5" />
              </g>

              {/* Main cables. */}
              <g stroke="#6FD4BE" strokeWidth="2.4" strokeLinecap="round" opacity="0.9">
                <path d="M36 242 C 96 238 148 148 190 96" />
                <path d="M190 96 C 250 208 350 208 410 96" />
                <path d="M410 96 C 452 148 504 238 564 242" />
              </g>

              {/* Deck: top surface, front face, right cap (axonometric depth). */}
              <path d="M30 258 L560 258 L584 242 L54 242 Z" fill="#1B3A66" />
              <path d="M30 258 L560 258 L560 271 L30 271 Z" fill="#12294A" />
              <path d="M560 258 L584 242 L584 254 L560 271 Z" fill="#0E2140" />
              {/* Deck edge highlight. */}
              <path d="M30 258 L560 258" stroke="rgba(62,207,178,0.55)" strokeWidth="1.4" />

              {/* Light currents travelling across the deck. */}
              <path className="authx-flow" d="M42 247 H552" stroke="#F07C2E" strokeWidth="2" strokeLinecap="round" opacity="0.85" />
              <path className="authx-flow authx-flow-slow" d="M42 252.5 H552" stroke="#3ECFB2" strokeWidth="1.6" strokeLinecap="round" opacity="0.55" />

              {/* Cable-to-deck nodes. */}
              <g fill="#3ECFB2" opacity="0.85">
                <circle cx="226" cy="244" r="2.6" />
                <circle cx="256" cy="244" r="2.6" />
                <circle cx="286" cy="244" r="2.6" />
                <circle cx="314" cy="244" r="2.6" />
                <circle cx="344" cy="244" r="2.6" />
                <circle cx="374" cy="244" r="2.6" />
              </g>

              {/* Origin platform (left) and the opportunity beacon (right). */}
              <rect x="14" y="246" width="30" height="12" rx="4" fill="#1B3A66" stroke="rgba(255,255,255,0.14)" />
              <circle className="authx-beacon" cx="576" cy="238" r="13" fill="rgba(62,207,178,0.22)" />
              <circle cx="576" cy="238" r="4.5" fill="#3ECFB2" />
              <circle cx="576" cy="238" r="8" stroke="rgba(62,207,178,0.4)" strokeWidth="1" />
            </svg>
          </div>

          {/* Near layer: floating interface fragments at shallow depth. */}
          <div className="authx-layer" style={{ '--z': '70px' }}>
            <div className="authx-frag authx-frag-a">
              <span className="authx-frag-ic"><UserRound /></span>
              <span>
                <span className="authx-frag-title" style={{ display: 'block' }}>Candidate</span>
                <span className="authx-frag-sub">Profile ready</span>
              </span>
            </div>

            <div className="authx-frag authx-frag-b">
              <span className="authx-frag-ic"><BriefcaseBusiness /></span>
              <span>
                <span className="authx-frag-title" style={{ display: 'block' }}>Opportunity matched</span>
                <span className="authx-frag-bar"><span /></span>
              </span>
            </div>

            <div className="authx-frag authx-frag-c">
              <span className="authx-frag-ic"><FileText /></span>
              <span>
                <span className="authx-frag-title" style={{ display: 'block' }}>Documents</span>
                <span className="authx-frag-sub">CV · cover letter</span>
              </span>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};

export default BridgeScene;