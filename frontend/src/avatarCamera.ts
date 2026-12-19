import type {Camera} from 'three';

/** Common framing for the live canvas, MP4 and geometry checks. */
export function positionAvatarCamera(camera:Camera){
 camera.position.set(0,1.282,1.965);
 camera.lookAt(0,1.282,0);
 camera.updateMatrixWorld(true);
}
