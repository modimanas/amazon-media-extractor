/** Anonymous workspace kept in the browser (local project persistence, no registration). */
export interface WorkspaceCreds {
  id: string;
  key: string;
}

const STORAGE_KEY = "ame.workspace.v1";
let pending: Promise<WorkspaceCreds> | null = null;

export function readWorkspace(): WorkspaceCreds | null {
  if (typeof window === "undefined") return null;
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    return raw ? (JSON.parse(raw) as WorkspaceCreds) : null;
  } catch {
    return null;
  }
}

export function saveWorkspace(creds: WorkspaceCreds) {
  window.localStorage.setItem(STORAGE_KEY, JSON.stringify(creds));
}

export function clearWorkspace() {
  window.localStorage.removeItem(STORAGE_KEY);
}

export async function ensureWorkspace(): Promise<WorkspaceCreds> {
  const existing = readWorkspace();
  if (existing) return existing;
  if (!pending) {
    pending = fetch("/api/workspaces", { method: "POST" })
      .then(async (r) => {
        if (!r.ok) throw new Error("Could not create workspace");
        const data = await r.json();
        const creds = { id: data.id, key: data.key };
        saveWorkspace(creds);
        return creds;
      })
      .finally(() => {
        pending = null;
      });
  }
  return pending;
}

/** A portable "recovery code" so the same workspace can be opened in another browser. */
export const encodeRecovery = (c: WorkspaceCreds) => btoa(`${c.id}:${c.key}`);
export function decodeRecovery(code: string): WorkspaceCreds | null {
  try {
    const [id, key] = atob(code.trim()).split(":");
    return id && key ? { id, key } : null;
  } catch {
    return null;
  }
}
