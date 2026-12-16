import { localDataAPI } from './api/localData';

interface ReadHandle extends FileSystemFileHandle {
  queryPermission(): Promise<PermissionState>;
  requestPermission(): Promise<PermissionState>;
}
interface Link { id: string; handle: ReadHandle; hash: string; copyId?: string }
type Picker = (options: object) => Promise<ReadHandle[]>;
const picker = (window as Window & { showOpenFilePicker?: Picker }).showOpenFilePicker;
export const canLinkFiles = !!picker && typeof indexedDB !== 'undefined';

let database: Promise<IDBDatabase> | undefined;
function openLinks() {
  return database ??= new Promise<IDBDatabase>((resolve, reject) => {
    const request = indexedDB.open('webtograph-linked-files', 1);
    request.onupgradeneeded = () => request.result.createObjectStore('links', {keyPath: 'id'});
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => { database = undefined; reject(request.error); };
  });
}

async function links(): Promise<Link[]> {
  if (!canLinkFiles) return [];
  const db = await openLinks();
  return new Promise((resolve, reject) => {
    const request = db.transaction('links').objectStore('links').getAll();
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
}

async function saveLink(link: Link) {
  const db = await openLinks();
  await new Promise<void>((resolve, reject) => {
    const tx = db.transaction('links', 'readwrite');
    tx.oncomplete = () => resolve();
    tx.onabort = () => reject(tx.error);
    tx.objectStore('links').put(link);
  });
}

async function readLinked(link: Link, first = false, interactive = true) {
  if (await link.handle.queryPermission() !== 'granted' && (!interactive || await link.handle.requestPermission() !== 'granted')) {
    throw new Error(`Allow read access to ${link.handle.name} to check its saved edits.`);
  }
  const file = await link.handle.getFile();
  if (file.size > 2 * 1024 * 1024) throw new Error(`${file.name} exceeds the 2 MiB limit.`);
  const digest = await crypto.subtle.digest('SHA-256', await file.arrayBuffer());
  const hash = Array.from(new Uint8Array(digest), b => b.toString(16).padStart(2, '0')).join('');
  if (!first && hash === link.hash) return;
  const response = await localDataAPI.upload(file, link.copyId);
  if (response.results[0]?.error) throw new Error(response.results[0].error);
  await saveLink({...link, hash});
  return response;
}

export async function chooseLinkedFile(existing?: { id: string; label: string }) {
  if (!picker) throw new Error('This browser supports snapshot imports only.');
  const [handle] = await picker.call(window, {types: [{description: 'Source files',
    accept: {'text/html': ['.html', '.htm'], 'text/plain': ['.txt'], 'text/csv': ['.csv']}}]});
  if (existing && handle.name !== existing.label) throw new Error(`Select the original file named ${existing.label}.`);
  const stored = await links();
  let prior: Link | undefined;
  for (const link of stored) {
    if (await handle.isSameEntry(link.handle) && (!existing || link.id === existing.id)) { prior = link; break; }
  }
  const previousId = existing?.id ?? prior?.id;
  const copyId = previousId ? previousId.match(/^upload:([^/]+)\//)?.[1] : crypto.randomUUID();
  const id = previousId ?? `upload:${copyId}/${handle.name.trim()}`;
  const link = {id, copyId, handle, hash: ''};
  const response = await readLinked(link, true);
  return {id, response: response!};
}

export async function checkLinkedFiles(source: string, savedIds: string[], interactive = true) {
  const updated: {id: string; version: number}[] = [];
  const notes: string[] = [];
  if (source && !source.startsWith('upload:')) return {updated, notes};
  for (const link of await links()) {
    if ((source && link.id !== source) || !savedIds.includes(link.id)) continue;
    try {
      const response = await navigator.locks.request('webtograph-file:' + link.id, async () => {
        const current = (await links()).find(item => item.id === link.id);
        if (current) return readLinked(current, false, interactive);
      });
      if (response && !response.results[0]?.unchanged) updated.push({id: link.id, version: response.results[0].version!});
    } catch (error) {
      if (source) throw error;
      notes.push(`Could not read ${link.handle.name}. Searched its last saved version.`);
    }
  }
  return {updated, notes};
}

export async function linkedIds() { return (await links()).map(link => link.id); }
