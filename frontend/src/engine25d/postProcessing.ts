import * as THREE from 'three';
import { EffectComposer } from 'three/examples/jsm/postprocessing/EffectComposer.js';
import { RenderPass } from 'three/examples/jsm/postprocessing/RenderPass.js';
import { UnrealBloomPass } from 'three/examples/jsm/postprocessing/UnrealBloomPass.js';
import { ShaderPass } from 'three/examples/jsm/postprocessing/ShaderPass.js';
import { OutputPass } from 'three/examples/jsm/postprocessing/OutputPass.js';

/**
 * Cinematic Post-Processing Pipeline (`postProcessing.ts`)
 *
 * Wraps Three.js rendering with:
 * - `EffectComposer` + `RenderPass`
 * - Subtle `UnrealBloomPass` (makes practical lanterns, attic moonlight windows,
 *   glowing eyes, and sparks bloom softly without washing out 2D ink outlines)
 * - `OutputPass` (exact ACESFilmicToneMapping + sRGB conversion)
 * - Custom lightweight GLSL cinema grading pass:
 *   - Deterministic organic `filmGrain` (hash of UV + uTime, ZERO Math.random)
 *   - Split-tone warm-highlights / deep-indigo-teal shadows color grading
 *   - Smooth optical cinema `vignette`
 *   - Horror/impact `chromaticAberration` burst triggered at shock beats
 *
 * Strictly `.dispose()`s render targets, passes, and shader materials for M3 8GB RAM discipline.
 */

const CinemaGradeShader = {
  uniforms: {
    tDiffuse: { value: null as THREE.Texture | null },
    uTime: { value: 0.0 },
    uChromatic: { value: 0.0 },
    uVignetteStrength: { value: 0.42 },
    uGrainAmount: { value: 0.024 },
    uShadowTint: { value: new THREE.Color('#0D1326') },
    uHighlightTint: { value: new THREE.Color('#FFD296') },
    uSplitToneMix: { value: 0.16 },
    uContrast: { value: 1.07 },
  },
  vertexShader: /* glsl */ `
    varying vec2 vUv;
    void main() {
      vUv = uv;
      gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
    }
  `,
  fragmentShader: /* glsl */ `
    uniform sampler2D tDiffuse;
    uniform float uTime;
    uniform float uChromatic;
    uniform float uVignetteStrength;
    uniform float uGrainAmount;
    uniform vec3 uShadowTint;
    uniform vec3 uHighlightTint;
    uniform float uSplitToneMix;
    uniform float uContrast;
    varying vec2 vUv;

    float hash12(vec2 p) {
      vec3 p3 = fract(vec3(p.xyx) * 0.1031);
      p3 += dot(p3, p3.yzx + 33.33);
      return fract((p3.x + p3.y) * p3.z);
    }

    void main() {
      vec2 centered = vUv - 0.5;
      float dist = length(centered);

      // Subtle radial chromatic aberration (amplified on horror/crash impact beats!)
      float ca = uChromatic * (0.35 + dist * 1.4);
      vec2 caOffset = centered * ca;
      float r = texture2D(tDiffuse, vUv + caOffset).r;
      float g = texture2D(tDiffuse, vUv).g;
      float b = texture2D(tDiffuse, vUv - caOffset).b;
      vec3 col = vec3(r, g, b);

      // Gentle filmic S-curve contrast around mid-grey
      col = clamp((col - 0.5) * uContrast + 0.5, 0.0, 1.0);

      // Motivated warm-highlight / cool-indigo-teal shadow split-tone grading
      float luma = dot(col, vec3(0.299, 0.587, 0.114));
      vec3 graded = mix(
        mix(col, col * 0.65 + uShadowTint * 0.55, (1.0 - smoothstep(0.0, 0.45, luma)) * uSplitToneMix),
        mix(col, col * uHighlightTint * 1.08, smoothstep(0.55, 1.0, luma) * (uSplitToneMix * 0.85)),
        smoothstep(0.35, 0.65, luma)
      );
      col = mix(col, graded, 0.88);

      // Smooth optical cinema vignette tinted with deep indigo-shadow color (NEVER muddy black!)
      float vig = smoothstep(0.38, 0.92, dist);
      col = mix(col, uShadowTint * 0.45, vig * uVignetteStrength);

      // Deterministic subtle organic 35mm film grain
      float grain = (hash12(vUv * vec2(1080.0, 1920.0) + fract(uTime * 17.37)) - 0.5) * uGrainAmount;
      col = clamp(col + grain, 0.0, 1.0);

      gl_FragColor = vec4(col, 1.0);
    }
  `,
};

export interface CinemaPostParams {
  timeSec: number;
  bloomStrength: number;
  bloomThreshold: number;
  chromaticAberration: number;
  vignetteStrength: number;
  shadowTintHex: string;
  highlightTintHex: string;
  splitToneMix: number;
  contrast: number;
}

export class CinemaPostProcessor {
  private readonly composer: EffectComposer;
  private readonly renderPass: RenderPass;
  private readonly bloomPass: UnrealBloomPass;
  private readonly outputPass: OutputPass;
  private readonly gradePass: ShaderPass;
  private disposed = false;

  constructor(
    renderer: THREE.WebGLRenderer,
    scene: THREE.Scene,
    camera: THREE.Camera,
    width: number,
    height: number
  ) {
    // Use HalfFloatType render target for clean HDR bloom without banding on M3 Metal GPU
    const rt = new THREE.WebGLRenderTarget(width, height, {
      type: THREE.HalfFloatType,
      samples: 2,
    });
    this.composer = new EffectComposer(renderer, rt);
    this.composer.setPixelRatio(1);
    this.composer.setSize(width, height);

    this.renderPass = new RenderPass(scene, camera);
    this.composer.addPass(this.renderPass);

    // Restrained cinematic bloom (Phase F: strictly calibrated so lamps/windows NEVER blow out into blinding white orbs!)
    this.bloomPass = new UnrealBloomPass(
      new THREE.Vector2(Math.round(width * 0.5), Math.round(height * 0.5)),
      0.18, // strength <= 0.22
      0.30, // radius <= 0.35
      0.92  // threshold >= 0.90 — keeps 2D ink lines, white hair/teeth, and props razor-crisp!
    );
    this.composer.addPass(this.bloomPass);

    // OutputPass applies ACESFilmicToneMapping + sRGB encoding cleanly before final grade
    this.outputPass = new OutputPass();
    this.composer.addPass(this.outputPass);

    this.gradePass = new ShaderPass(CinemaGradeShader);
    this.composer.addPass(this.gradePass);
  }

  public render(params: CinemaPostParams): void {
    if (this.disposed) return;
    // Enforce Phase F anti-overbloom guardrails strictly across every live web render!
    this.bloomPass.strength = Math.max(0.0, Math.min(0.22, params.bloomStrength));
    this.bloomPass.threshold = Math.max(0.90, params.bloomThreshold);
    this.bloomPass.radius = 0.30;

    const u = this.gradePass.uniforms;
    u.uTime.value = params.timeSec;
    u.uChromatic.value = params.chromaticAberration;
    u.uVignetteStrength.value = params.vignetteStrength;
    (u.uShadowTint.value as THREE.Color).set(params.shadowTintHex);
    (u.uHighlightTint.value as THREE.Color).set(params.highlightTintHex);
    u.uSplitToneMix.value = params.splitToneMix;
    u.uContrast.value = params.contrast;

    this.composer.render();
  }

  public dispose(): void {
    if (this.disposed) return;
    this.disposed = true;
    this.bloomPass.dispose();
    this.gradePass.dispose();
    this.outputPass.dispose();
    this.renderPass.dispose();
    this.composer.dispose();
  }
}
