import {defineConfig,loadEnv} from 'vite';
import react from '@vitejs/plugin-react';
import tailwind from '@tailwindcss/vite';
import {Agent} from 'node:http';

async function modelAt(port:number){
 try{
  const r=await fetch('http://127.0.0.1:'+port+'/api/neural/health',{signal:AbortSignal.timeout(2000),redirect:'error'});
  return r.ok?await r.json():null;
 }catch{return null}
}
export default defineConfig(async ({command,mode})=>{
 const env=loadEnv(mode,__dirname,'SIGNBRIDGE_');
 let port=process.env.SIGNBRIDGE_QA==='1'?8014:8001;
 if(command==='serve'&&port===8001&&env.SIGNBRIDGE_ROLLING_UPGRADE==='1'){
  const current=await modelAt(8001);
  if(current?.model==='MaDiS-How2Sign'){
   const next=await modelAt(8015);
   if(next?.ready&&next.model==='SignBridge GRU + CNN'&&/^local-gru-[a-f0-9]{16}$/.test(next.revision))port=8015;
  }
 }
 const agent=new Agent({keepAlive:true,maxSockets:8,maxFreeSockets:4});
 const proxy={target:'http://127.0.0.1:'+port,agent};
 return {plugins:[react(),tailwind()],server:{proxy:{'/api':proxy,'/assets':proxy}}};
});
