"use client";
import { useQueryClient } from "@tanstack/react-query";
import { useCallback, useState } from "react";
import { toast } from "sonner";
import { api, media, triggerDownload } from "./api";
import type { ExportRequest } from "./types";

/** Creates a ZIP export, tracks its progress in a toast, and downloads it when ready. */
export function useExport() {
  const qc = useQueryClient();
  const [busy, setBusy] = useState(false);

  const run = useCallback(
    async (body: ExportRequest, label = "Preparing ZIP") => {
      setBusy(true);
      const toastId = toast.loading(`${label}…`);
      try {
        let job = await api.createExport(body);
        qc.invalidateQueries({ queryKey: ["exports"] });
        const started = Date.now();
        while (job.status === "queued" || job.status === "running") {
          await new Promise((r) => setTimeout(r, 1000));
          job = await api.exportJob(job.id);
          toast.loading(`${label}… ${Math.round(job.progress * 100)}%`, { id: toastId });
          if (Date.now() - started > 30 * 60_000) throw new Error("Export is taking unusually long; check the Download Center.");
        }
        qc.invalidateQueries({ queryKey: ["exports"] });
        if (job.status === "failed") throw new Error(job.error || "Export failed");
        toast.success(`${job.filename} is ready`, { id: toastId, description: `${job.file_count} files` });
        triggerDownload(media.exportFile(job.id), job.filename ?? undefined);
        return job;
      } catch (e) {
        toast.error((e as Error).message, { id: toastId });
        return null;
      } finally {
        setBusy(false);
      }
    },
    [qc],
  );
  return { run, busy };
}
