import { clearWorkspace, ensureWorkspace } from "./workspace";
import type {
  Asset, Batch, BatchDetail, Category, ExportJob, ExportRequest, ProductDetail, ProductSummary, ReviewRow, Stats,
} from "./types";

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

async function request<T>(path: string, init: RequestInit = {}, retried = false): Promise<T> {
  const ws = await ensureWorkspace();
  const headers = new Headers(init.headers);
  headers.set("X-Workspace-Id", ws.id);
  headers.set("X-Workspace-Key", ws.key);
  if (init.body && !(init.body instanceof FormData)) headers.set("Content-Type", "application/json");
  const res = await fetch(`/api${path}`, { ...init, headers });
  if (res.status === 401 && !retried) {
    clearWorkspace(); // workspace removed server-side: start a fresh one
    return request<T>(path, init, true);
  }
  if (!res.ok) {
    let msg = res.statusText;
    try {
      const body = await res.json();
      msg = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
    } catch {}
    throw new ApiError(res.status, msg);
  }
  return (await res.json()) as T;
}

const json = (body: unknown) => JSON.stringify(body);

export const api = {
  stats: () => request<Stats>("/stats"),
  reviewText: (text: string) => request<{ rows: ReviewRow[]; truncated: boolean }>("/imports/review", { method: "POST", body: json({ text }) }),
  reviewCsv: (file: File) => {
    const fd = new FormData();
    fd.append("file", file);
    return request<{ rows: ReviewRow[]; truncated: boolean }>("/imports/csv", { method: "POST", body: fd });
  },
  startBatch: (urls: string[], source: string, name?: string, reextract = false) =>
    request<Batch>("/batches", { method: "POST", body: json({ urls, source, name, reextract }) }),
  batches: (limit = 50) => request<Batch[]>(`/batches?limit=${limit}`),
  batch: (id: string) => request<BatchDetail>(`/batches/${id}`),
  retryFailed: (id: string) => request<{ requeued: number }>(`/batches/${id}/retry-failed`, { method: "POST" }),
  resumeBatch: (id: string) => request<{ requeued: number }>(`/batches/${id}/resume`, { method: "POST" }),
  deleteBatch: (id: string, deleteProducts = false) => request(`/batches/${id}?delete_products=${deleteProducts}`, { method: "DELETE" }),
  products: (params: { status?: string; q?: string; batch_id?: string } = {}) => {
    const qs = new URLSearchParams(Object.entries(params).filter(([, v]) => v) as [string, string][]);
    return request<ProductSummary[]>(`/products?${qs}`);
  },
  product: (id: string) => request<ProductDetail>(`/products/${id}`),
  retryProduct: (id: string) => request<ProductSummary>(`/products/${id}/retry`, { method: "POST" }),
  deleteProduct: (id: string) => request(`/products/${id}`, { method: "DELETE" }),
  setPrimary: (id: string, assetId: string) => request<ProductDetail>(`/products/${id}`, { method: "PATCH", body: json({ primary_asset_id: assetId }) }),
  reorder: (id: string, assetIds: string[]) => request<ProductDetail>(`/products/${id}/order`, { method: "PUT", body: json({ asset_ids: assetIds }) }),
  assets: (params: { kind?: string; category?: string; product_id?: string; section?: string } = {}) => {
    const qs = new URLSearchParams(Object.entries(params).filter(([, v]) => v) as [string, string][]);
    return request<Asset[]>(`/assets?${qs}`);
  },
  patchAsset: (id: string, body: { category?: Category; selected?: boolean; custom_name?: string | null }) =>
    request<Asset>(`/assets/${id}`, { method: "PATCH", body: json(body) }),
  bulkAssets: (asset_ids: string[], action: "select" | "deselect" | "move", category?: Category) =>
    request<{ updated: number }>("/assets/bulk", { method: "POST", body: json({ asset_ids, action, category }) }),
  createExport: (body: ExportRequest) => request<ExportJob>("/exports", { method: "POST", body: json(body) }),
  exports: () => request<ExportJob[]>("/exports"),
  exportJob: (id: string) => request<ExportJob>(`/exports/${id}`),
};

export const media = {
  thumb: (id: string) => `/api/media/${id}/thumb`,
  file: (id: string) => `/api/media/${id}/file`,
  download: (id: string) => `/api/media/${id}/file?download=1`,
  exportFile: (id: string) => `/api/media/exports/${id}`,
};

/** Downloads that need workspace headers (catalog CSV/XLSX/JSON) are fetched then saved as blobs. */
export async function downloadAuthed(path: string, fallbackName: string) {
  const ws = await ensureWorkspace();
  const res = await fetch(`/api${path}`, { headers: { "X-Workspace-Id": ws.id, "X-Workspace-Key": ws.key } });
  if (!res.ok) throw new ApiError(res.status, "Download failed");
  const blob = await res.blob();
  const cd = res.headers.get("content-disposition") || "";
  const name = /filename="([^"]+)"/.exec(cd)?.[1] || fallbackName;
  triggerDownload(URL.createObjectURL(blob), name, true);
}

export function triggerDownload(href: string, name?: string, revoke = false) {
  const a = document.createElement("a");
  a.href = href;
  if (name) a.download = name;
  document.body.appendChild(a);
  a.click();
  a.remove();
  if (revoke) setTimeout(() => URL.revokeObjectURL(href), 5000);
}
