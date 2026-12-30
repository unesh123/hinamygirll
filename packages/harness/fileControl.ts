import { promises as fs } from 'node:fs';
import path from 'node:path';
import type { Control, Steer } from './harness.ts';

type Ctl = { pause: boolean; cancel: boolean; steers: Steer[] };
const EMPTY: Ctl = { pause: false, cancel: false, steers: [] };

export class FileControl implements Control {
  private dir: string;
  private locks = new Map<string, Promise<void>>();
  constructor(dir: string) { this.dir = dir; }
  private f(id: string) { return path.join(this.dir, `${id.replace(/[^\w-]/g, '_')}.control.json`); }

  async read(id: string): Promise<Ctl> {
    try { return { ...EMPTY, ...JSON.parse(await fs.readFile(this.f(id), 'utf8')) }; }
    catch (e: any) { if (e.code === 'ENOENT') return { ...EMPTY }; throw e; }
  }
  private async write(id: string, c: Ctl) {
    await fs.mkdir(this.dir, { recursive: true });
    const tmp = `${this.f(id)}.${process.pid}.${Date.now()}.tmp`;
    await fs.writeFile(tmp, JSON.stringify(c));
    await fs.rename(tmp, this.f(id));
  }
  private async mutate(id: string, fn: (c: Ctl) => void) {
    const prev = this.locks.get(id) ?? Promise.resolve();
    const next = prev.then(async () => { const c = await this.read(id); fn(c); await this.write(id, c); });
    this.locks.set(id, next.catch(() => {}));
    return next;
  }
  pause(id: string) { return this.mutate(id, c => { c.pause = true; }); }
  unpause(id: string) { return this.mutate(id, c => { c.pause = false; }); }
  cancel(id: string) { return this.mutate(id, c => { c.cancel = true; }); }
  steer(id: string, text: string, replan = false) {
    const s: Steer = {
      id: `st_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 7)}`,
      text: text.slice(0, 2000),
      replan,
    };
    return this.mutate(id, c => { c.steers.push(s); }).then(() => s);
  }
}
