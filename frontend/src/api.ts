import { ConfigInfo, SessionInfo } from './types';

const base = '';

async function j<T>(r: Response): Promise<T> {
  if (!r.ok) throw new Error(await r.text());
  return r.json();
}

export const api = {
  config: () => fetch(`${base}/api/config`).then(r => j<ConfigInfo>(r)),
  health: () => fetch(`${base}/health`).then(r => j<{status:string}>(r)),
  diagnostics: () => fetch(`${base}/api/diagnostics`).then(r => j<any>(r)),
  createSession: (proactive_mode: boolean) =>
    fetch(`${base}/api/session`, {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({proactive_mode})}).then(r => j<SessionInfo>(r)),
  endSession: (id: string) => fetch(`${base}/api/session/${id}/end`, {method:'POST'}).then(r => j<any>(r)),
  conversation: (id: string) => fetch(`${base}/api/conversation/${id}`).then(r => j<any>(r)),
};
