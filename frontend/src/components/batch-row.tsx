"use client";
import Link from "next/link";
import { ChevronRightIcon, FileSpreadsheetIcon, LinkIcon, ListIcon } from "lucide-react";
import { Thumb } from "@/components/common";
import { Badge } from "@/components/ui/badge";
import { Progress } from "@/components/ui/progress";
import type { Batch } from "@/lib/types";

export const BATCH_STATUS: Record<Batch["status"], { label: string; variant: "success" | "warning" | "info" | "secondary" | "danger" }> = {
  queued: { label: "Queued", variant: "secondary" },
  running: { label: "Running", variant: "info" },
  completed: { label: "Completed", variant: "success" },
  completed_with_errors: { label: "Completed with errors", variant: "warning" },
  cancelled: { label: "Cancelled", variant: "secondary" },
};

export function BatchRow({ batch, actions }: { batch: Batch; actions?: React.ReactNode }) {
  const c = batch.counts;
  const done = c.completed + c.partial + c.failed;
  const pct = c.total ? Math.round((done / c.total) * 100) : 0;
  const Icon = batch.source === "csv" ? FileSpreadsheetIcon : batch.source === "single" ? LinkIcon : ListIcon;
  const st = BATCH_STATUS[batch.status];
  return (
    <div className="group flex items-center gap-4 rounded-xl border bg-white p-3 pr-4 shadow-xs transition-shadow hover:shadow-md">
      <div className="flex -space-x-3">
        {(batch.preview_asset_ids.length ? batch.preview_asset_ids.slice(0, 3) : [null]).map((id, i) => (
          <Thumb key={i} assetId={id} className="size-12 rounded-lg border-2 border-white shadow-xs" />
        ))}
      </div>
      <Link href={`/extractions/${batch.id}`} className="min-w-0 flex-1">
        <div className="flex items-center gap-2">
          <Icon className="size-3.5 shrink-0 text-zinc-400" />
          <span className="truncate text-sm font-medium">{batch.product_title || batch.name}</span>
        </div>
        <div className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1">
          <Progress value={pct} className="h-1.5 max-w-48" indicatorClassName={c.failed && !c.pending && !c.processing ? "bg-amber-500" : undefined} />
          <span className="text-xs tabular-nums text-muted-foreground">
            {done}/{c.total} · {c.completed + c.partial} done{c.failed ? ` · ${c.failed} failed` : ""}
          </span>
          <span className="text-xs text-muted-foreground">{new Date(batch.created_at).toLocaleString()}</span>
        </div>
      </Link>
      <div className="hidden text-right sm:block">
        <Badge variant={st.variant}>{st.label}</Badge>
      </div>
      {actions}
      <Link href={`/extractions/${batch.id}`} aria-label="Open">
        <ChevronRightIcon className="size-4 text-zinc-300 group-hover:text-zinc-500" />
      </Link>
    </div>
  );
}
