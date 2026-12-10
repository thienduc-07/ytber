import * as THREE from 'three';

/**
 * Motivated Lighting & Colored Shadows Rig (`@RicksClips3000` Look)
 *
 * Strictly enforces:
 * - Zero flat ambient lighting and zero pure #000000 shadows.
 * - Low warm golden-hour sunset key (#FFD08A) + rich twilight indigo/violet shadow fill (#2C2F54).
 * - Brightest practical light pool right near Character A's face (glowing railway lantern).
 * - Dramatic sunset rim light + warm plum atmospheric depth fog (THREE.FogExp2).
 */

export interface LightingRigHandle {
  group: THREE.Group;
  sunKey: THREE.DirectionalLight;
  hemiFill: THREE.HemisphereLight;
  coolBounce: THREE.DirectionalLight;
  rimLight: THREE.DirectionalLight;
  lanternLight: THREE.PointLight;
  bossAccentLight: THREE.PointLight;
  updateForTime: (timeSec: number) => void;
  getCharacterLightTint: (characterId: 'engineer' | 'boss', timeSec: number) => THREE.Color;
  dispose: () => void;
}

/**
 * Shared `slow_dread` horror practical light flicker curve:
 * Organic sputtering warm-orange tungsten (`#FF8C3A`) dipping unpredictably into
 * eerie cold-blue (`#5EC2FF`) flashes on haunted/reveal beats.
 */
export function evaluateHorrorLightFlicker(timeSec: number): {
  intensityFactor: number;
  colorHex: number;
} {
  const wave =
    Math.sin(timeSec * 13.7) * 0.45 +
    Math.sin(timeSec * 29.3 + 1.1) * 0.35 +
    Math.cos(timeSec * 5.2) * 0.2;
  // Brief cold-blue supernatural sputter spikes
  if (wave < -0.62) {
    return { intensityFactor: 0.42 + (wave + 1.0) * 0.4, colorHex: 0x5ec2ff };
  }
  if (wave > 0.72) {
    return { intensityFactor: 1.28, colorHex: 0xffb454 };
  }
  return { intensityFactor: 0.85 + wave * 0.25, colorHex: 0xffa648 };
}

/**
 * Creates a soft 3D Volumetric Light Shaft cone (streaming from streetlamps,
 * moonlight attic windows, or practical oil sconces) using a custom feathered
 * additive Canvas gradient + subtle dust glints.
 */
export function createVolumetricLightShaft(options: {
  origin: THREE.Vector3;
  target: THREE.Vector3;
  colorHex: number;
  topRadius?: number;
  bottomRadius?: number;
  opacity?: number;
}): {
  mesh: THREE.Mesh;
  geometry: THREE.BufferGeometry;
  material: THREE.MeshBasicMaterial;
  texture: THREE.CanvasTexture;
} {
  const dir = new THREE.Vector3().subVectors(options.target, options.origin);
  const length = Math.max(0.5, dir.length());
  const topR = options.topRadius ?? 0.22;
  const botR = options.bottomRadius ?? 1.55;

  // Feathered vertical & soft edge gradient texture so cone has zero hard polygonal rims
  const c = document.createElement('canvas');
  c.width = 64;
  c.height = 256;
  const ctx = c.getContext('2d')!;
  const grad = ctx.createLinearGradient(0, 0, 0, 256);
  grad.addColorStop(0.0, 'rgba(255, 255, 255, 0.92)');
  grad.addColorStop(0.22, 'rgba(255, 250, 236, 0.52)');
  grad.addColorStop(0.68, 'rgba(255, 240, 210, 0.16)');
  grad.addColorStop(1.0, 'rgba(255, 230, 190, 0.0)');
  ctx.fillStyle = grad;
  ctx.fillRect(0, 0, 64, 256);

  const texture = new THREE.CanvasTexture(c);
  texture.colorSpace = THREE.SRGBColorSpace;
  texture.needsUpdate = true;

  const geometry = new THREE.CylinderGeometry(topR, botR, length, 24, 1, true);
  // Shift cylinder so top is at origin (0,0,0) and beam extends down -Y
  geometry.translate(0, -length * 0.5, 0);

  // Soft edge-feathered additive gradient shader material so volumetric cones NEVER show hard triangle edges!
  const material = new THREE.ShaderMaterial({
    uniforms: {
      uColor: { value: new THREE.Color(options.colorHex) },
      uOpacity: { value: options.opacity ?? 0.22 },
    },
    vertexShader: /* glsl */ `
      varying vec2 vUv;
      varying vec3 vNormalView;
      varying vec3 vViewDir;
      void main() {
        vUv = uv;
        vec4 mvPos = modelViewMatrix * vec4(position, 1.0);
        vNormalView = normalize(normalMatrix * normal);
        vViewDir = normalize(-mvPos.xyz);
        gl_Position = projectionMatrix * mvPos;
      }
    `,
    fragmentShader: /* glsl */ `
      uniform vec3 uColor;
      uniform float uOpacity;
      varying vec2 vUv;
      varying vec3 vNormalView;
      varying vec3 vViewDir;
      void main() {
        // Soft Fresnel fade at silhouette edges -> zero hard geometric cone lines!
        float edgeFade = pow(abs(dot(normalize(vNormalView), normalize(vViewDir))), 1.75);
        // Vertical attenuation from bright source (vUv.y = 1) down to ground mist (vUv.y = 0)
        float vertFade = smoothstep(0.0, 0.78, vUv.y) * (1.0 - smoothstep(0.92, 1.0, vUv.y));
        float alpha = edgeFade * vertFade * uOpacity;
        gl_FragColor = vec4(uColor, alpha);
      }
    `,
    transparent: true,
    blending: THREE.AdditiveBlending,
    depthWrite: false,
    side: THREE.DoubleSide,
  });

  const mesh = new THREE.Mesh(geometry, material);
  mesh.position.copy(options.origin);
  // Align local -Y axis along `dir`
  const down = new THREE.Vector3(0, -1, 0);
  const quat = new THREE.Quaternion().setFromUnitVectors(down, dir.clone().normalize());
  mesh.quaternion.copy(quat);
  mesh.renderOrder = 12;

  return { mesh, geometry, material: material as unknown as THREE.MeshBasicMaterial, texture };
}

export function createMotivatedLightingRig(
  scene: THREE.Scene,
  lanternWorldPos: THREE.Vector3,
  bossWorldPos: THREE.Vector3
): LightingRigHandle {
  const group = new THREE.Group();
  group.name = 'MotivatedLightingRig';

  // Atmospheric depth fog (warm plum-dusk haze — never black or muddy grey)
  scene.fog = new THREE.FogExp2(0x63455f, 0.022);

  // 1. Colored Hemisphere Fill: apricot sunset sky vs deep indigo-violet canyon bounce (#2C2F54)
  // This ensures every shadow trough retains rich chromatic violet-indigo life.
  const hemiFill = new THREE.HemisphereLight(0xffc384, 0x2c2f54, 1.25);
  hemiFill.position.set(0, 18, 0);
  group.add(hemiFill);

  // 2. Motivated Low Golden-Hour Sunset Key Light
  const sunKey = new THREE.DirectionalLight(0xffd08a, 2.45);
  sunKey.position.set(-9.5, 7.2, -11.5);
  sunKey.target.position.set(0, 1.0, 0.5);
  sunKey.castShadow = true;
  sunKey.shadow.mapSize.width = 2048;
  sunKey.shadow.mapSize.height = 2048;
  sunKey.shadow.camera.near = 1.0;
  sunKey.shadow.camera.far = 42.0;
  sunKey.shadow.camera.left = -12;
  sunKey.shadow.camera.right = 12;
  sunKey.shadow.camera.top = 12;
  sunKey.shadow.camera.bottom = -12;
  sunKey.shadow.bias = -0.00045;
  sunKey.shadow.normalBias = 0.025;
  sunKey.shadow.radius = 2.6;
  group.add(sunKey);
  group.add(sunKey.target);

  // 3. Cool Indigo Canyon Wall Bounce (fills shadow sides with twilight blue-violet)
  const coolBounce = new THREE.DirectionalLight(0x52589c, 0.92);
  coolBounce.position.set(11.0, 5.5, 9.0);
  coolBounce.target.position.set(0, 1.0, 0);
  group.add(coolBounce);
  group.add(coolBounce.target);

  // 4. Warm Sunset Rim / Back-Kick Light skimming rocks, trestle beams & rail edges
  const rimLight = new THREE.DirectionalLight(0xff8a47, 1.35);
  rimLight.position.set(4.5, 4.8, -14.0);
  rimLight.target.position.set(0, 1.2, 2.0);
  group.add(rimLight);
  group.add(rimLight.target);

  // 5. Practical Motivated Railway Lantern Pool — brightest warm light right beside Character A
  const lanternLight = new THREE.PointLight(0xffae4a, 6.5, 9.5, 1.5);
  lanternLight.position.copy(lanternWorldPos);
  lanternLight.castShadow = false; // Sun handles primary cast shadows cleanly within M3 8GB RAM budget
  group.add(lanternLight);

  // 6. Subtle dramatic warm-magenta backlight accent near Character B that intensifies on his furious snap
  const bossAccentLight = new THREE.PointLight(0xff7752, 1.6, 7.0, 1.6);
  bossAccentLight.position.set(bossWorldPos.x - 0.8, bossWorldPos.y + 2.3, bossWorldPos.z + 1.4);
  group.add(bossAccentLight);

  scene.add(group);

  const engColor = new THREE.Color();
  const bossColor = new THREE.Color();

  const updateForTime = (timeSec: number) => {
    // Organic subtle practical lantern flicker (gentle warm pulse, never harsh strobe)
    const flicker =
      1.0 + 0.045 * Math.sin(timeSec * 9.3) + 0.028 * Math.sin(timeSec * 17.1 + 1.2);
    lanternLight.intensity = 6.4 * flicker;

    // Beat 2 (3.5s - 6.5s): Heighten dramatic magenta/crimson tension accent on the furious boss
    const isBossFurious = timeSec >= 3.52 && timeSec < 6.52;
    if (isBossFurious) {
      const surge = Math.exp(-Math.max(0, timeSec - 3.52) * 3.5);
      bossAccentLight.color.setHex(0xff5268);
      bossAccentLight.intensity = 3.2 + surge * 2.4;
      hemiFill.groundColor.setHex(0x322959);
    } else {
      bossAccentLight.color.setHex(0xffaa64);
      bossAccentLight.intensity = 1.55;
      hemiFill.groundColor.setHex(0x2c2f54);
    }
  };

  /**
   * Computes subtle room-light integration tint for each 2D cutout character so it sits
   * organically inside the 3D golden-hour + violet shadow environment instead of looking pasted on.
   */
  const getCharacterLightTint = (
    characterId: 'engineer' | 'boss',
    timeSec: number
  ): THREE.Color => {
    if (characterId === 'engineer') {
      // Bathed in the warm golden lantern pool + sunset rim
      const pulse = 0.015 * Math.sin(timeSec * 9.3);
      engColor.setRGB(1.0, 0.945 + pulse, 0.875 + pulse);
      return engColor;
    }
    // Boss stands deeper in midground canyon shadow -> slightly cooler lavender-sunset integration,
    // shifting subtly warmer/punchier during his Beat 2 furious outburst
    if (timeSec >= 3.52 && timeSec < 6.52) {
      bossColor.setRGB(1.0, 0.89, 0.91);
    } else {
      bossColor.setRGB(0.91, 0.86, 0.94);
    }
    return bossColor;
  };

  const dispose = () => {
    sunKey.shadow.map?.dispose();
    scene.remove(group);
  };

  return {
    group,
    sunKey,
    hemiFill,
    coolBounce,
    rimLight,
    lanternLight,
    bossAccentLight,
    updateForTime,
    getCharacterLightTint,
    dispose,
  };
}
