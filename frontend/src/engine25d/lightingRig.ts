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
    return { intensityFactor: 1.28, colorHex: 0xff9a44 };
  }
  return { intensityFactor: 0.82 + wave * 0.28, colorHex: 0xff8c3a };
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
