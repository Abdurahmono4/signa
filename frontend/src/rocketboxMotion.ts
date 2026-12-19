import * as THREE from 'three';
import {createNeuralClip} from './neuralMotion';
import type {NeuralMotion} from './neuralMotion';
/** Presentation-only rest pose. This is never a dictionary entry or an ASL sign. */
export function createRocketboxIdleClip(model:THREE.Object3D){
 const frame=Array(133).fill(0);
 // Lower the extended-arm reference, with a little elbow flexion forward.
 frame[14]=-1.36;frame[17]=1.36;
 frame[19]=-.12;frame[22]=.12;
 const clip=createNeuralClip(model,{fps:24,frames:[frame]},ROCKETBOX_TARGETS,true,rocketboxReference(model,false));
 clip.name='Relaxed presentation rest (not a sign)';
 return clip;
}
export const ROCKETBOX_TARGETS:Readonly<Record<string,string>>=Object.freeze(Object.fromEntries([
 ['neck_01','Bip01_Neck'],['head','Bip01_Head'],['jaw','Bip01_MJaw'],
 ...(['l','r'] as const).flatMap(side=>{
  const prefix=`Bip01_${side.toUpperCase()}_`;
  return [['clavicle','Clavicle'],['upperarm','UpperArm'],['lowerarm','Forearm'],['hand','Hand']].map(([from,to])=>[`${from}_${side}`,prefix+to]).concat(
   ['thumb','index','middle','ring','pinky'].flatMap((finger,index)=>[1,2,3].map(joint=>[`${finger}_0${joint}_${side}`,`${prefix}Finger${index}${joint===1?'':joint-1}`])));
 }),
]));
export function createRocketboxClip(model:THREE.Object3D,motion:NeuralMotion){
 const clip=createNeuralClip(model,motion,ROCKETBOX_TARGETS,true,rocketboxReference(model,true));
 softenFingerReversals(clip,motion.fps);
 return Object.assign(clip,{retargeting:{method:'smplx-to-rocketbox-pip-v11',verified:false,
  warning:'Arm rest directions are calibrated geometrically. Palm roll, source hand mean and facial semantics still require validation.'}});
}

/** Match arm rest directions before applying source rotation deltas.
 * The destination's A pose is not the source's extended-arm reference.
 * Keep skin bind matrices and bone lengths intact; only emitted rotations change.
 */
export function rocketboxReference(model:THREE.Object3D,straighten=true){
 model.updateMatrixWorld(true);
 const refs=new Map<string,THREE.Quaternion>();
 for(const side of ['L','R']){
  const prefix=`Bip01_${side}_`,axis=new THREE.Vector3(side==='L'?1:-1,0,0);
  const get=(suffix:string)=>{const bone=model.getObjectByName(prefix+suffix);if(!(bone instanceof THREE.Bone))throw Error(`Missing calibration joint ${prefix+suffix}`);return bone};
  const position=(bone:THREE.Object3D)=>bone.getWorldPosition(new THREE.Vector3());
  const align=(bone:THREE.Bone,child:THREE.Bone)=>{
   const direction=position(child).sub(position(bone));
   if(direction.lengthSq()<1e-10)throw Error('Arm reference has a zero-length segment.');
   return new THREE.Quaternion().setFromUnitVectors(direction.normalize(),axis);
  };
  for(const [from,to] of [['UpperArm','Forearm'],['Forearm','Hand']]){
   const bone=get(from),q=align(bone,get(to));
   refs.set(bone.name,q.multiply(bone.getWorldQuaternion(new THREE.Quaternion())).normalize());
  }
  const hand=get('Hand'),handCorrection=align(hand,get('Finger2'));
  const register=(bone:THREE.Bone,correction:THREE.Quaternion)=>{
   refs.set(bone.name,correction.clone().multiply(bone.getWorldQuaternion(new THREE.Quaternion())).normalize());
  };
  register(hand,handCorrection);
  for(let i=0;i<5;i++){
   const base=get(`Finger${i}`),middle=get(`Finger${i}1`),distal=get(`Finger${i}2`);
   register(base,handCorrection);
   // The mesh is bound with a small PIP curl. Remove that offset from
   // the moving reference only. Keep MCP splay and the thumb's own axes.
   const correction=handCorrection.clone();
   if(straighten&&i!==0){
    const proximal=position(middle).sub(position(base));
    const intermediate=position(distal).sub(position(middle));
    if(Math.min(proximal.lengthSq(),intermediate.lengthSq())<1e-10)throw Error('Invalid finger segment length.');
    correction.multiply(new THREE.Quaternion().setFromUnitVectors(intermediate.normalize(),proximal.normalize()));
   }
   // Apply the same delta to the last joint to preserve its local bend.
   register(middle,correction);
   register(distal,correction);
  }
 }
 return refs;
}


/** Dampen only small one-frame reversals. Keep holds, fast bends and
 * clip endpoints exact. Read all neighbours from the unfiltered lane. */
export function softenFingerReversals(clip:THREE.AnimationClip,fps:number){
 if(fps<20)return;
 const a=new THREE.Quaternion(),b=a.clone(),c=a.clone(),mid=a.clone();
 const limit=THREE.MathUtils.degToRad(1);
 for(const lane of clip.tracks){
  if(!/^Bip01_[LR]_Finger[0-4][12]?\.quaternion$/.test(lane.name))continue;
  const q=lane.values.slice();
  for(let i=1;i<lane.times.length-1;i++){
   // Three.js can collapse sections with identical keys.
   if(lane.times[i+1]-lane.times[i-1]>2.01/fps)continue;
   a.fromArray(q,4*i-4).normalize();
   b.fromArray(q,4*i).normalize();
   c.fromArray(q,4*i+4).normalize();
   const incoming=a.angleTo(b),outgoing=b.angleTo(c);
   if(Math.max(incoming,outgoing)>6*limit||Math.min(incoming,outgoing)<.05*limit)continue;
   if(a.angleTo(c)>.6*Math.max(incoming,outgoing))continue;
   mid.copy(a).slerp(c,.5);
   const deviation=b.angleTo(mid);
   if(deviation>0)b.slerp(mid,Math.min(.45,limit/deviation)).normalize().toArray(lane.values,i*4);
  }
 }
}
