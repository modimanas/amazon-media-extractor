"use client";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";
import { ArrowLeftIcon, CheckCircle2Icon, Clock3Icon, DownloadIcon, Loader2Icon, PlayIcon, RotateCwIcon, XCircleIcon } from "lucide-react";
import { toast } from "sonner";
import { BATCH_STATUS } from "@/components/batch-row";
import { PageHeader, StatusBadge, Thumb } from "@/components/common";
import { ProductCard } from "@/components/product-card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Progress } from "@/components/ui/progress";
import { Skeleton } from "@/components/ui/skeleton";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { api } from "@/lib/api";
import { useExport } from "@/lib/use-export";
import { cn, formatPrice, timeAgo } from "@/lib/utils";

type View = "all" | "completed" | "pending" | "failed";

export default function ExtractionPage() {
  const { id } = useParams<{ id: string }>();
  const qc = useQueryClient();
  const [view, setView] = useState<View>("all");
  const [mode, setMode] = useState<"cards" | "list">("cards");
  const { run, busy } = useExport();
  const q = useQuery({
    queryKey: ["batch", id],
    queryFn: () => api.batch(id),
    refetchInterval: (query) => (query.state.data && ["queued", "running"].includes(query.state.data.status) ? 2000 : false),
  });
  const refresh = () => qc.invalidateQueries({ queryKey: ["batch", id] });
  const retry = useMutation({
    mutationFn: () => api.retryFailed(id),
    onSuccess: (r) => (toast.success(`Retrying ${r.requeued} product(s)`), refresh()),
    onError: (e: Error) => toast.error(e.message),
  });
  const resume = useMutation({
    mutationFn: () => api.resumeBatch(id),
    onSuccess: (r) => (toast.success(r.requeued ? `Resumed ${r.requeued} product(s)` : "Nothing to resume"), refresh()),
  });
  const retryOne = useMutation({ mutationFn: (pid: string) => api.retryProduct(pid), onSuccess: refresh, onError: (e: Error) => toast.error(e.message) });

  if (q.isLoading || !q.data) return <Skeleton className="h-64" />;
  const b = q.data;
  const c = b.counts;
  const done = c.completed + c.partial + c.failed;
  const pct = c.total ? (done / c.total) * 100 : 0;
  const active = b.status === "running" || b.status === "queued";
  const items = b.items.filter((i) => {
    const s = i.product.status;
    if (view === "completed") return s === "completed" || s === "partial";
    if (view === "failed") return s === "failed";
    if (view === "pending") return s === "pending" || s === "queued" || s === "processing";
    return true;
  });

  return (
    <>
      <Link href="/history" className="mb-3 inline-flex items-center gap-1 text-sm text-muted-foreground hover:text-foreground">
        <ArrowLeftIcon className="size-3.5" /> Extraction history
      </Link>
      <PageHeader
        title={b.name}
        description={
          <span className="flex items-center gap-2">
            <Badge variant={BATCH_STATUS[b.status].variant}>{BATCH_STATUS[b.status].label}</Badge> Started {timeAgo(b.created_at)}
          </span>
        }
        actions={
          <>
            {active && (
              <Button variant="outline" onClick={() => resume.mutate()} disabled={resume.isPending}>
                <PlayIcon /> Resume
              </Button>
            )}
            {c.failed + c.partial > 0 && (
              <Button variant="outline" onClick={() => retry.mutate()} disabled={retry.isPending}>
                <RotateCwIcon /> Retry failed ({c.failed + c.partial})
              </Button>
            )}
            <Button
              variant="brand"
              disabled={busy || c.completed + c.partial === 0}
              onClick={() => run({ preset: "full_catalog", product_ids: b.items.map((i) => i.product.id), label: b.name }, "Building catalog ZIP")}
            >
              <DownloadIcon /> Download ZIP
            </Button>
          </>
        }
      />

      <div className="mb-6 rounded-xl border bg-white p-5 shadow-xs">
        <div className="mb-3 flex items-center justify-between text-sm">
          <span className="font-medium">{active ? "Extracting products…" : "Extraction finished"}</span>
          <span className="tabular-nums text-muted-foreground">
            {done} of {c.total} processed
          </span>
        </div>
        <Progress value={pct} className="h-2.5" />
        <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
          {[
            { label: "Completed", value: c.completed + c.partial, icon: CheckCircle2Icon, cls: "text-emerald-600" },
            { label: "Processing", value: c.processing, icon: Loader2Icon, cls: cn("text-indigo-600", c.processing && "animate-spin") },
            { label: "Pending", value: c.pending, icon: Clock3Icon, cls: "text-zinc-500" },
            { label: "Failed", value: c.failed, icon: XCircleIcon, cls: "text-red-600" },
          ].map((s) => (
            <div key={s.label} className="flex items-center gap-2.5 rounded-lg bg-zinc-50 px-3 py-2">
              <s.icon className={cn("size-4", s.cls)} />
              <span className="text-xs text-muted-foreground">{s.label}</span>
              <span className="ml-auto font-semibold tabular-nums">{s.value}</span>
            </div>
          ))}
        </div>
      </div>

      <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
        <Tabs value={view} onValueChange={(v) => setView(v as View)}>
          <TabsList>
            <TabsTrigger value="all">All ({c.total})</TabsTrigger>
            <TabsTrigger value="completed">Completed ({c.completed + c.partial})</TabsTrigger>
            <TabsTrigger value="pending">Pending ({c.pending + c.processing})</TabsTrigger>
            <TabsTrigger value="failed">Failed ({c.failed})</TabsTrigger>
          </TabsList>
        </Tabs>
        <Tabs value={mode} onValueChange={(v) => setMode(v as "cards" | "list")}>
          <TabsList>
            <TabsTrigger value="cards">Cards</TabsTrigger>
            <TabsTrigger value="list">List</TabsTrigger>
          </TabsList>
        </Tabs>
      </div>

      {mode === "cards" ? (
        <div className="grid grid-cols-2 gap-4 md:grid-cols-3 xl:grid-cols-4 2xl:grid-cols-5">
          {items.map((i) => (
            <ProductCard key={i.id} product={i.product} onRetry={() => retryOne.mutate(i.product.id)} />
          ))}
        </div>
      ) : (
        <div className="overflow-hidden rounded-xl border bg-white">
          {items.map((i) => (
            <div key={i.id} className="flex items-center gap-3 border-b px-4 py-2.5 last:border-0">
              <Thumb assetId={i.product.primary_asset_id} className="size-10 rounded-md" />
              <div className="min-w-0 flex-1">
                <Link href={`/products/${i.product.id}`} className="block truncate text-sm font-medium hover:text-brand">
                  {i.product.title || i.input_url}
                </Link>
                <div className="truncate text-xs text-muted-foreground">
                  {i.product.marketplace} · {i.product.asin} · {formatPrice(i.product.price_current, i.product.currency, i.product.price_text)}
                  {i.reused && " · reused from an earlier extraction"}
                  {i.product.error_message && <span className="text-red-600"> · {i.product.error_message}</span>}
                </div>
              </div>
              <span className="hidden text-xs tabular-nums text-muted-foreground sm:block">
                {i.product.image_count} img · {i.product.video_count} vid
              </span>
              <StatusBadge status={i.product.status} />
              {i.product.status === "failed" && (
                <Button size="icon-sm" variant="ghost" onClick={() => retryOne.mutate(i.product.id)} aria-label="Retry">
                  <RotateCwIcon />
                </Button>
              )}
            </div>
          ))}
        </div>
      )}
    </>
  );
}
