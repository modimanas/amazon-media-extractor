"use client";
import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { ArrowRightIcon, CheckCircle2Icon, FilmIcon, ImagesIcon, PackageIcon, PlusIcon, XCircleIcon, LayersIcon } from "lucide-react";
import { BatchRow } from "@/components/batch-row";
import { EmptyState, PageHeader, StatCard } from "@/components/common";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { api } from "@/lib/api";

export default function Dashboard() {
  const stats = useQuery({ queryKey: ["stats"], queryFn: api.stats, refetchInterval: 5000 });
  const batches = useQuery({
    queryKey: ["batches", 8],
    queryFn: () => api.batches(8),
    refetchInterval: (q) => (q.state.data?.some((b) => b.status === "running" || b.status === "queued") ? 2000 : 10000),
  });
  const s = stats.data;

  return (
    <>
      <PageHeader
        title="Dashboard"
        description="Collect product images, A+ content, videos and prices from Amazon product pages."
        actions={
          <Button variant="brand" asChild>
            <Link href="/new">
              <PlusIcon /> New extraction
            </Link>
          </Button>
        }
      />
      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
        {s ? (
          <>
            <StatCard label="Total products" value={s.total_products} icon={PackageIcon} />
            <StatCard label="Total images" value={s.total_images} icon={ImagesIcon} tone="indigo" />
            <StatCard label="A+ images" value={s.aplus_images} icon={LayersIcon} tone="violet" />
            <StatCard label="Total videos" value={s.total_videos} icon={FilmIcon} tone="violet" />
            <StatCard label="Completed" value={s.completed} icon={CheckCircle2Icon} tone="emerald" />
            <StatCard label="Failed" value={s.failed} icon={XCircleIcon} tone="red" />
          </>
        ) : (
          Array.from({ length: 6 }).map((_, i) => <Skeleton key={i} className="h-[92px]" />)
        )}
      </div>

      <div className="mt-10 mb-3 flex items-center justify-between">
        <h2 className="text-base font-semibold">Recent extraction projects</h2>
        <Link href="/history" className="flex items-center gap-1 text-sm text-muted-foreground hover:text-foreground">
          View all <ArrowRightIcon className="size-3.5" />
        </Link>
      </div>
      {batches.isLoading ? (
        <div className="space-y-2">
          {Array.from({ length: 3 }).map((_, i) => <Skeleton key={i} className="h-20" />)}
        </div>
      ) : batches.data?.length ? (
        <div className="space-y-2">{batches.data.map((b) => <BatchRow key={b.id} batch={b} />)}</div>
      ) : (
        <EmptyState
          icon={ImagesIcon}
          title="No extractions yet"
          description="Paste Amazon product links or upload a CSV. Each product gets its own gallery with every image, A+ banner and video we can find."
          action={
            <Button variant="brand" asChild>
              <Link href="/new">Start your first extraction</Link>
            </Button>
          }
        />
      )}
    </>
  );
}
