export interface Mp4Info {
  width: number;
  height: number;
  duration: number;
  fps: number;
  frames: number;
  video: string;
  audio: { codec: string; channels: number; sampleRate: number; duration: number } | null;
}

interface Box {
  type: string;
  start: number;
  body: number;
  end: number;
}

function children(v: DataView, from: number, to: number): Box[] {
  const out: Box[] = [];
  let at = from;
  while (at + 8 <= to) {
    let size = v.getUint32(at);
    const type = String.fromCharCode(v.getUint8(at + 4), v.getUint8(at + 5), v.getUint8(at + 6), v.getUint8(at + 7));
    let body = at + 8;
    if (size === 1) {
      size = Number(v.getBigUint64(at + 8));
      body = at + 16;
    } else if (size === 0) size = to - at;
    if (size < 8 || at + size > to) break;
    out.push({ type, start: at, body, end: at + size });
    at += size;
  }
  return out;
}

const find = (v: DataView, parent: Box, type: string) => children(v, parent.body, parent.end).find((b) => b.type === type);
const fourcc = (v: DataView, at: number) => String.fromCharCode(v.getUint8(at), v.getUint8(at + 1), v.getUint8(at + 2), v.getUint8(at + 3));

function timing(v: DataView, b: Box) {
  const ver = v.getUint8(b.body);
  return ver === 1
    ? { scale: v.getUint32(b.body + 20), length: Number(v.getBigUint64(b.body + 24)) }
    : { scale: v.getUint32(b.body + 12), length: v.getUint32(b.body + 16) };
}

/** Reads an MP4's own headers: picture size, length, frame count and whether a sound track is inside. */
export async function mp4Info(blob: Blob): Promise<Mp4Info> {
  const v = new DataView(await blob.arrayBuffer());
  const top = children(v, 0, v.byteLength);
  const moov = top.find((b) => b.type === 'moov');
  if (!top.some((b) => b.type === 'ftyp') || !moov) throw new Error('The file is not a complete MP4 (no header).');
  const mvhd = find(v, moov, 'mvhd');
  const movie = mvhd ? timing(v, mvhd) : { scale: 1, length: 0 };
  const info: Mp4Info = { width: 0, height: 0, duration: movie.length / movie.scale, fps: 0, frames: 0, video: '', audio: null };
  for (const trak of children(v, moov.body, moov.end).filter((b) => b.type === 'trak')) {
    const tkhd = find(v, trak, 'tkhd');
    const mdia = find(v, trak, 'mdia');
    if (!mdia) continue;
    const hdlr = find(v, mdia, 'hdlr');
    const mdhd = find(v, mdia, 'mdhd');
    const stbl = (() => {
      const minf = find(v, mdia, 'minf');
      return minf && find(v, minf, 'stbl');
    })();
    if (!hdlr || !mdhd || !stbl) continue;
    const kind = fourcc(v, hdlr.body + 8);
    const t = timing(v, mdhd);
    const stsd = find(v, stbl, 'stsd');
    const entry = stsd ? stsd.body + 8 : 0;
    const codec = stsd ? fourcc(v, entry + 4) : '';
    if (kind === 'vide') {
      const stts = find(v, stbl, 'stts');
      let frames = 0;
      if (stts) for (let i = 0, n = v.getUint32(stts.body + 4); i < n; i++) frames += v.getUint32(stts.body + 8 + i * 8);
      info.frames = frames;
      info.video = codec;
      if (tkhd) {
        info.width = v.getUint32(tkhd.end - 8) / 65536;
        info.height = v.getUint32(tkhd.end - 4) / 65536;
      }
      const secs = t.length / t.scale;
      info.fps = secs > 0 ? Math.round((frames / secs) * 100) / 100 : 0;
    } else if (kind === 'soun' && stsd) {
      info.audio = { codec, channels: v.getUint16(entry + 24), sampleRate: v.getUint16(entry + 32), duration: t.length / t.scale };
    }
  }
  return info;
}
