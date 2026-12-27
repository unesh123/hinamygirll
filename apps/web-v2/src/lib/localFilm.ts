import type { Attachment, ArtifactRecord } from './types';
import { assetFile, getAsset } from './assetStore';
import { getPendingFile } from '@/components/chat/attachments';

export const filmModel = 'Spark-X2.5-1.7B';
const headers = { 'X-Hina-Film': '1' };

export async function localFilm(prompt: string, files: Attachment[], signal: AbortSignal, report: (s:string)=>void) {
  if (files.length > 1 || files.some(f => f.kind !== 'video' || f.error || !/\.mp4$/i.test(f.name))) {
    throw new Error('Choose a single MP4 reference or remove the attachment.');
  }
  const data = new FormData();
  data.set('prompt', prompt);
  const a = files[0];
  if (a) {
    const stored = a.assetId ? await getAsset(a.assetId) : null;
    const file = getPendingFile(a.id) || (stored && assetFile(stored));
    if (!file) throw new Error('The reference is unavailable. Please attach it again.');
    if (file.size > 200 * 1024 * 1024) throw new Error('The MP4 reference must be under 200 MiB.');
    data.set('reference', file);
  }
  report(a ? 'Sending the reference to the local renderer…' : 'Starting local film…');
  const base = '/api/local-film';
  const response = await fetch(base, { method:'POST', headers, body:data, signal });
  if (!response.ok) {
    const detail = (await response.json().catch(()=>({}))).detail;
    throw new Error(typeof detail === 'string' ? detail : 'Local film request rejected ('+response.status+').');
  }
  const {id} = await response.json();
  if (!/^[0-9a-f]{32}$/.test(id)) throw new Error('Invalid film job ID.');
  const url = base + '/' + id;
  const stop = () => { void fetch(url+'/stop', {method:'POST', headers, keepalive:true}).catch(()=>{}); };
  signal.addEventListener('abort',stop,{once:true});
  try {
    const deadline = Date.now() + 240000;
    while (Date.now() < deadline) {
      if (signal.aborted) { stop(); throw new Error('Stopped'); }
      const res = await fetch(url,{signal,cache:'no-store'});
      if (!res.ok) throw new Error('Could not check local film ('+res.status+').');
      const job = await res.json();
      if (job.status === 'completed') {
        const out = job.output;
        const artifacts:ArtifactRecord[] = [{artifactId:id, kind:'video', version:1, url:url+'/film.mp4',
          meta:{filename:out.setting+'.mp4',output:out}}];
        if (out.captions) artifacts.push({artifactId:id+'-cc',kind:'captions',version:1,url:url+'/captions.srt',meta:{filename:'Captions.srt'}});
        return {artifacts, content:'Rendered locally in '+out.seconds+'s · '+out.frames+' frames · '+
          (out.audio_rms ? 'Original score and effects' : 'Silent')+
          (out.reference ? ' · Style sampled from '+out.reference.samples+' frames' : '')};
      }
      if (job.status !== 'running') throw new Error(job.progress || 'Render failed');
      report(job.progress);
      await new Promise(resolve=>setTimeout(resolve,500));
    }
    stop();
    throw new Error('Local render exceeded four minutes. Stop requested.');
  } finally { signal.removeEventListener('abort',stop); }
}
