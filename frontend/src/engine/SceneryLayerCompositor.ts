import type { WorldZoneSpecV2 } from '../schema/storyboardV2';
import { rasterizeSvgToImageCached } from './svgPropRenderer';

/**
 * V4.6 Universal Infinite Scenery Compositor (`src/engine/SceneryLayerCompositor.ts`)
 *
 * Implements Tier 1 (`zone.backdropLayers`: `far_bg`, `mid_bg`, `floor_stage`, `fg_frame`)
 * and Tier 2 (`zone.backdropImagePath`) multi-layer parallax compositing directly on the
 * live 2.5D output canvas with overscan clamping (ZERO black borders during pan/zoom/shake)
 * and smooth Gaussian Depth of Field (`2.5–3.5px`) on `closeup_face` / `extreme_eyes` / `rack_focus`.
 */

interface PreparedZoneScenery {
  tier: 'tier1_svg' | 'tier2_image';
  horizonYNorm: number;
  farBg?: HTMLImageElement | null;
  midBg?: HTMLImageElement | null;
  floorStage?: HTMLImageElement | null;
  fgFrame?: HTMLImageElement | null;
  backdropImg?: HTMLImageElement | null;
}

const PARALLAX_SPEEDS = {
  far_bg: 0.15,
  mid_bg: 0.48,
  floor_stage: 1.0,
  fg_frame: 1.45,
} as const;

const AMBIENT_HEX_BY_MOOD: Record<string, string> = {
  golden_daylight: '#FFECC6',
  warm_interior: '#FFE0B2',
  oil_lamp_flicker: '#FFB260',
  moonlit_cold: '#92BCF5',
  night_streetlamps: '#ACC4EE',
  overcast_dramatic: '#B8C6D6',
  neon_sci_fi: '#84E0FF',
  ocean_moonlight: '#88BAEC',
};

function loadImageElement(src: string): Promise<HTMLImageElement | null> {
  return new Promise((resolve) => {
    const img = new Image();
    img.crossOrigin = 'anonymous';
    img.onload = () => resolve(img);
    img.onerror = () => resolve(null);
    img.src = src;
  });
}

export function getZoneAmbientHex(zone: WorldZoneSpecV2 | undefined): string {
  const mood = zone?.lightingMood || 'golden_daylight';
  return AMBIENT_HEX_BY_MOOD[mood] || '#FFE8C6';
}

export class SceneryLayerCompositor {
  private readonly prepared = new Map<string, PreparedZoneScenery>();
  private readonly urlImageCache = new Map<string, HTMLImageElement>();

  public async prepareZones(zones: WorldZoneSpecV2[]): Promise<void> {
    this.prepared.clear();
    await Promise.all(
      zones.map(async (z) => {
        const horizonYNorm = Math.max(0.55, Math.min(0.78, z.horizonYNorm ?? 0.68));
        const bl = z.backdropLayers;
        const hasSvgLayers = Boolean(bl && (bl.far_bg || bl.mid_bg || bl.floor_stage || bl.fg_frame));

        if (hasSvgLayers && bl) {
          const [farBg, midBg, floorStage, fgFrame] = await Promise.all([
            bl.far_bg ? rasterizeSvgToImageCached(bl.far_bg) : Promise.resolve(null),
            bl.mid_bg ? rasterizeSvgToImageCached(bl.mid_bg) : Promise.resolve(null),
            bl.floor_stage ? rasterizeSvgToImageCached(bl.floor_stage) : Promise.resolve(null),
            bl.fg_frame ? rasterizeSvgToImageCached(bl.fg_frame) : Promise.resolve(null),
          ]);
          if (farBg || midBg || floorStage || fgFrame) {
            this.prepared.set(z.id, {
              tier: 'tier1_svg',
              horizonYNorm,
              farBg,
              midBg,
              floorStage,
              fgFrame,
            });
            return;
          }
        }

        if (z.backdropImagePath && z.backdropImagePath.trim().length > 0) {
          const src = z.backdropImagePath.trim();
          let img: HTMLImageElement | null = this.urlImageCache.get(src) || null;
          if (!img) {
            img = await loadImageElement(src);
            if (img) this.urlImageCache.set(src, img);
          }
          if (img) {
            this.prepared.set(z.id, {
              tier: 'tier2_image',
              horizonYNorm,
              backdropImg: img,
            });
          }
        }
      })
    );
  }

  public hasPreparedScenery(zoneId: string): boolean {
    return this.prepared.has(zoneId);
  }

  private drawOverscanParallaxImage(
    ctx: CanvasRenderingContext2D,
    img: HTMLImageElement,
    outW: number,
    outH: number,
    panX: number,
    panY: number,
    parallaxRate: number,
    zoom: number,
    blurPx: number,
    overscanScale = 1.44
  ): void {
    const effZoom = Math.max(1.0, Math.min(1.8, zoom));
    const iw = img.naturalWidth || img.width || outW;
    const ih = img.naturalHeight || img.height || outH;
    // Scale image to cover at least `overscanScale * outW` x `outH` so pan/zoom NEVER reveals black borders!
    const baseDrawW = Math.max(outW * overscanScale, outH * (iw / Math.max(1, ih)));
    const baseDrawH = Math.max(outH * (overscanScale > 1.3 ? 1.12 : 1.0), baseDrawW * (ih / Math.max(1, iw)));
    const drawW = baseDrawW * effZoom;
    const drawH = baseDrawH * effZoom;

    const maxShiftX = Math.max(0, (drawW - outW) * 0.5);
    const maxShiftY = Math.max(0, (drawH - outH) * 0.5);
    const dx = Math.max(-maxShiftX, Math.min(maxShiftX, -panX * parallaxRate));
    const dy = Math.max(-maxShiftY, Math.min(maxShiftY, -panY * parallaxRate));

    const x = (outW - drawW) * 0.5 + dx;
    const y = (outH - drawH) * 0.5 + dy;

    ctx.save();
    if (blurPx > 0.25) {
      ctx.filter = `blur(${blurPx.toFixed(1)}px)`;
    }
    ctx.drawImage(img, x, y, drawW, drawH);
    ctx.restore();
  }

  /**
   * Draws Tier-1 (`far_bg` -> `mid_bg` -> `floor_stage`) OR Tier-2 (`backdropImagePath`)
   * BEHIND the transparent WebGL character/prop layer!
   */
  public drawBackdropBehindCharacters(
    ctx: CanvasRenderingContext2D,
    zoneId: string,
    outW: number,
    outH: number,
    panOffsetPx: { x: number; y: number },
    zoomFactor: number,
    dofStrength: number
  ): boolean {
    const prep = this.prepared.get(zoneId);
    if (!prep) return false;

    const blurPx = dofStrength > 0.05 ? 3.0 * Math.min(1, dofStrength) : 0;

    ctx.save();
    ctx.fillStyle = '#182438';
    ctx.fillRect(0, 0, outW, outH);

    if (prep.tier === 'tier1_svg') {
      if (prep.farBg) {
        this.drawOverscanParallaxImage(ctx, prep.farBg, outW, outH, panOffsetPx.x, panOffsetPx.y, PARALLAX_SPEEDS.far_bg, zoomFactor, blurPx, 1.44);
      }
      if (prep.midBg) {
        this.drawOverscanParallaxImage(ctx, prep.midBg, outW, outH, panOffsetPx.x, panOffsetPx.y, PARALLAX_SPEEDS.mid_bg, zoomFactor, blurPx, 1.44);
      }
      if (prep.floorStage) {
        // Keep floor stage crisp under character feet!
        this.drawOverscanParallaxImage(ctx, prep.floorStage, outW, outH, panOffsetPx.x, panOffsetPx.y, PARALLAX_SPEEDS.floor_stage, zoomFactor, 0, 1.44);
      }
    } else if (prep.backdropImg) {
      this.drawOverscanParallaxImage(ctx, prep.backdropImg, outW, outH, panOffsetPx.x, panOffsetPx.y, 0.45, zoomFactor, blurPx, 1.35);
    }

    ctx.restore();
    return true;
  }

  /**
   * Draws optional Tier-1 `fg_frame` (1.45x foreground parallax) IN FRONT of characters!
   */
  public drawForegroundFrame(
    ctx: CanvasRenderingContext2D,
    zoneId: string,
    outW: number,
    outH: number,
    panOffsetPx: { x: number; y: number },
    zoomFactor: number
  ): void {
    const prep = this.prepared.get(zoneId);
    if (!prep || prep.tier !== 'tier1_svg' || !prep.fgFrame) return;
    this.drawOverscanParallaxImage(
      ctx,
      prep.fgFrame,
      outW,
      outH,
      panOffsetPx.x,
      panOffsetPx.y,
      PARALLAX_SPEEDS.fg_frame,
      zoomFactor,
      0.8,
      1.44
    );
  }

  public dispose(): void {
    this.prepared.clear();
    this.urlImageCache.clear();
  }
}
