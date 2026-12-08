"use client";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { HistoryIcon, Trash2Icon } from "lucide-react";
import { toast } from "sonner";
import { BatchRow } from "@/components/batch-row";
import { EmptyState, PageHeader } from "@/components/common";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { api } from "@/lib/api";

export default function HistoryPage() {
  const qc = useQueryClient();
  const batches = useQuery({
    queryKey: ["batches", 200],
    queryFn: () => api.batches(200),
    refetchInterval: (q) => (q.state.data?.some((b) => b.status === "running" || b.status === "queued") ? 2500 : false),
  });
  const del = useMutation({
    mutationFn: ({ id, products }: { id: string; products: boolean }) => api.deleteBatch(id, products),
    onSuccess: () => (toast.success("Deleted"), qc.invalidateQueries()),
  });

  return (
    <>
      <PageHeader title="Extraction history" description="All extraction projects in this workspace, newest first." />
      {batches.isLoading ? (
        <div className="space-y-2">{Array.from({ length: 5 }).map((_, i) => <Skeleton key={i} className="h-20" />)}</div>
      ) : batches.data?.length ? (
        <div className="space-y-2">
          {batches.data.map((b) => (
            <BatchRow
              key={b.id}
              batch={b}
              actions={
                <Button
                  size="icon-sm"
                  variant="ghost"
                  aria-label="Delete"
                  onClick={() => {
                    if (!confirm("Delete this extraction project from history?")) return;
                    const products = confirm("Also delete its products and downloaded files? (Products used by other projects are kept.)");
                    del.mutate({ id: b.id, products });
                  }}
                >
                  <Trash2Icon className="text-zinc-400" />
                </Button>
              }
            />
          ))}
        </div>
      ) : (
        <EmptyState icon={HistoryIcon} title="No history yet" action={<Button asChild variant="brand"><Link href="/new">New extraction</Link></Button>} />
      )}
    </>
  );
}
