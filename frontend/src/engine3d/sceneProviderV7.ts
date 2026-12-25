/** Lightweight provider seam for future Kit / Story / Script scene implementations. */
import type { Object3D, Scene } from 'three';
import type { BeatV7, StoryboardV7 } from './typesV7';

export interface SceneProviderBuildContextV7 {
  scene: Scene;
  storyboard: StoryboardV7;
}

export interface SceneProviderUpdateContextV7 {
  scene: Scene;
  storyboard: StoryboardV7;
  beat: BeatV7;
  beatNorm: number;
  timeSec: number;
}

/** Contract only; EngineV7Runtime continues to own the current scene implementation. */
export interface SceneProviderV7 {
  build(context: SceneProviderBuildContextV7): void | Promise<void>;
  update(context: SceneProviderUpdateContextV7): void;
  dispose(): void;
  getSockets?(): ReadonlyMap<string, Object3D>;
}
