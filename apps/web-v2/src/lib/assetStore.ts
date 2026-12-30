export interface StoredAsset {
  id: string;
  name: string;
  type: string;
  size: number;
  blob: Blob;
  createdAt: number;
}

const DB = 'hina-assets';
const STORE = 'assets';
let opening: Promise<IDBDatabase> | null = null;

function db() {
  opening ??= new Promise<IDBDatabase>((resolve, reject) => {
    const req = indexedDB.open(DB, 1);
    req.onupgradeneeded = () => req.result.createObjectStore(STORE, { keyPath: 'id' });
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => {
      opening = null;
      reject(new Error('This browser blocked HINA from saving files (private mode or storage disabled).'));
    };
  });
  return opening;
}

function tx<T>(mode: IDBTransactionMode, run: (s: IDBObjectStore) => IDBRequest<T>) {
  return db().then(
    (d) =>
      new Promise<T>((resolve, reject) => {
        const t = d.transaction(STORE, mode);
        const req = run(t.objectStore(STORE));
        t.oncomplete = () => resolve(req.result);
        t.onerror = () => reject(t.error);
        t.onabort = () =>
          reject(
            t.error?.name === 'QuotaExceededError'
              ? new Error('Not enough browser storage left for this file. Remove old chats or free disk space.')
              : t.error ?? new Error('Saving the file was cancelled.'),
          );
      }),
  );
}

/** Copies a file into HINA's project storage in chunks so large videos report progress, then saves it under a stable id. */
export async function storeAsset(file: File, onProgress: (p: number) => void): Promise<StoredAsset> {
  const reader = file.stream().getReader();
  const parts: BlobPart[] = [];
  let read = 0;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    parts.push(value);
    read += value.byteLength;
    onProgress(file.size ? Math.min(0.95, (read / file.size) * 0.95) : 0.5);
  }
  if (read !== file.size) throw new Error(`Only ${read} of ${file.size} bytes could be read.`);
  const asset: StoredAsset = {
    id: `as_${crypto.randomUUID().slice(0, 12)}`,
    name: file.name,
    type: file.type,
    size: file.size,
    blob: new Blob(parts, { type: file.type }),
    createdAt: Date.now(),
  };
  await tx('readwrite', (s) => s.put(asset));
  onProgress(1);
  return asset;
}

export const getAsset = (id: string) => tx<StoredAsset | undefined>('readonly', (s) => s.get(id)).then((a) => a ?? null);

/** Resolves a local IndexedDB asset, falling back to the authenticated backend download endpoint for server-side `asset-...` IDs. */
export async function getStoredOrRemoteAsset(id: string, name = 'media', type = 'application/octet-stream'): Promise<StoredAsset | null> {
  const local = await getAsset(id).catch(() => null);
  if (local) return local;
  if (!id || !id.startsWith('asset-')) return null;
  try {
    const { authHeaders, getBackendUrl } = await import('@/lib/backend');
    const base = getBackendUrl();
    if (!base) return null;
    const res = await fetch(`${base}/api/creative/assets/${encodeURIComponent(id)}/download`, {
      headers: authHeaders(),
    });
    if (!res.ok) return null;
    const blob = await res.blob();
    if (!blob || blob.size === 0) return null;
    const resolvedType = (res.headers.get('content-type') || type || blob.type || 'application/octet-stream').split(';')[0].trim();
    return {
      id,
      name,
      type: resolvedType,
      size: blob.size,
      blob,
      createdAt: Date.now(),
    };
  } catch {
    return null;
  }
}

export const assetFile = (a: StoredAsset) => new File([a.blob], a.name, { type: a.type });
