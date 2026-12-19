// Usage: node scripts/check-hand-framing.mjs storage/neural [other motion roots]
// Project every decoded joint into the tightest permitted center crop.
import fs from 'node:fs';
import assert from 'node:assert/strict';
import ts from '../frontend/node_modules/typescript/lib/typescript.js';
import * as THREE from '../frontend/node_modules/three/build/three.module.js';
import {clone} from '../frontend/node_modules/three/examples/jsm/utils/SkeletonUtils.js';
import {naturalModel} from './check-natural-avatar.mjs';
const root=new URL('../',import.meta.url),three=new URL('frontend/node_modules/three/build/three.module.js',root).href;
function compile(path,replacements=[]){let code=fs.readFileSync(new URL(path,root),'utf8');for(const [a,b] of replacements)code=code.replaceAll(a,b);return 'data:text/javascript;base64,'+Buffer.from(ts.transpileModule(code,{compilerOptions:{module:ts.ModuleKind.ESNext,target:ts.ScriptTarget.ES2022}}).outputText).toString('base64')}
const neural=compile('frontend/src/neuralMotion.ts',[["'three'",JSON.stringify(three)],["'three/examples/jsm/utils/SkeletonUtils.js'",JSON.stringify(new URL('frontend/node_modules/three/examples/jsm/utils/SkeletonUtils.js',root).href)]]);
const {validateNeuralMotion}=await import(neural);
const {createRocketboxClip}=await import(compile('frontend/src/rocketboxMotion.ts',[["'three'",JSON.stringify(three)],["'./neuralMotion'",JSON.stringify(neural)]]));
const {AvatarPlayback}=await import(compile('frontend/src/avatarPlayback.ts',[["'three'",JSON.stringify(three)]]));
import path from 'node:path';
const {positionAvatarCamera}=await import(compile('frontend/src/avatarCamera.ts'));
const camera=new THREE.PerspectiveCamera(28,4/3,.1,100);
positionAvatarCamera(camera);
const posed=clone(naturalModel),mixer=new THREE.AnimationMixer(posed),player=new AvatarPlayback(mixer);
const hands=[];
posed.traverse(b=>{if(b.isBone&&/^Bip01_[LR]_(Finger|Hand)/.test(b.name))hands.push(b)});
assert.ok(hands.length>=32);
const bounds=new THREE.Box3(),v=new THREE.Vector3();
let poses=0,clips=0,clipped=0,span=0;
for(const dir of process.argv.slice(2)){
 for(const file of fs.readdirSync(dir,{recursive:true})){
  if(path.basename(file)!=='motion.json')continue;
  const m=JSON.parse(fs.readFileSync(path.join(dir,file),'utf8'));
  const clip=createRocketboxClip(naturalModel,m);
  clips++;
  for(let i=0;i<validateNeuralMotion(m).length;i++){
   player.sample(clip,i/m.fps);
   posed.updateMatrixWorld(true);
   let outside=false;
   for(const b of hands){
    v.setFromMatrixPosition(b.matrixWorld).project(camera);
    bounds.expandByPoint(v);
    if(Math.abs(v.x)>.64||Math.abs(v.y)>1)outside=true;
    if(b.name.endsWith('Finger2')){
     const wrist=new THREE.Vector3().setFromMatrixPosition(b.parent.matrixWorld).project(camera);
     span+=Math.hypot((v.x-wrist.x)*512,(v.y-wrist.y)*384);
    }
   }
   poses++;if(outside)clipped++;
  }
  player.dispose();mixer.uncacheClip(clip);
 }
}
console.log({clips,poses,clipped,bounds,wristToMiddleBasePx:span/(poses*2)});
assert.ok(poses>0);
assert.equal(clipped,0);
