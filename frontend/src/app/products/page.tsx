"use client";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";
import { DownloadIcon, PackageIcon, PlusIcon, SearchIcon } from "lucide-react";
import { toast } from "sonner";
import { EmptyState, PageHeader } from "@/components/common";
import { ProductCard } from "@/components/product-card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { api } from "@/lib/api";
import { useExport } from "@/lib/use-export";

export default function ProductsPage() {
  const [status, setStatus] = useState("all");
  const [q, setQ] = useState("");
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const qc = useQueryClient();
  const { run, busy } = useExport();
  const products = useQuery({
    queryKey: ["products", status, q],
    queryFn: () => api.products({ status: status === "all" ? undefined : status, q: q || undefined }),
    refetchInterval: (query) => (query.state.data?.some((p) => ["queued", "processing", "pending"].includes(p.status)) ? 2500 : false),
  });
  const retry = useMutation({
    mutationFn: (id: string) => api.retryProduct(id),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["products"] }),
    onError: (e: Error) => toast.error(e.message),
  });
  const list = products.data ?? [];
  const ids = [...selected];

  return (
    <>
      <PageHeader
        title="My products"
        description="Every product has its own gallery. Open one to arrange, select and download its assets."
        actions={
          <Button variant="brand" asChild>
            <Link href="/new">
              <PlusIcon /> Add products
            </Link>
          </Button>
        }
      />
      <div className="mb-5 flex flex-wrap items-center gap-3">
        <Tabs value={status} onValueChange={setStatus}>
          <TabsList>
            <TabsTrigger value="all">All</TabsTrigger>
            <TabsTrigger value="completed">Completed</TabsTrigger>
            <TabsTrigger value="pending">In progress</TabsTrigger>
            <TabsTrigger value="failed">Failed</TabsTrigger>
          </TabsList>
        </Tabs>
        <div className="relative w-full max-w-xs">
          <SearchIcon className="absolute left-3 top-1/2 size-4 -translate-y-1/2 text-zinc-400" />
          <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search title, brand or ASIN" className="pl-9" />
        </div>
        <div className="ml-auto flex items-center gap-2">
          {list.length > 0 && (
            <Button variant="ghost" size="sm" onClick={() => setSelected(selected.size === list.length ? new Set() : new Set(list.map((p) => p.id)))}>
              {selected.size === list.length ? "Clear selection" : "Select all"}
            </Button>
          )}
          {selected.size > 0 && (
            <>
              <Button size="sm" variant="outline" disabled={busy} onClick={() => run({ preset: "selected_products_images", product_ids: ids }, `Zipping images of ${ids.length} products`)}>
                <DownloadIcon /> Images ({ids.length})
              </Button>
              <Button size="sm" variant="brand" disabled={busy} onClick={() => run({ preset: "full_catalog", product_ids: ids }, "Building catalog ZIP")}>
                <DownloadIcon /> Full catalog ({ids.length})
              </Button>
            </>
          )}
        </div>
      </div>
      {products.isLoading ? (
        <div className="grid grid-cols-2 gap-4 md:grid-cols-3 xl:grid-cols-4">
          {Array.from({ length: 8 }).map((_, i) => <Skeleton key={i} className="aspect-[3/4]" />)}
        </div>
      ) : list.length ? (
        <div className="grid grid-cols-2 gap-4 md:grid-cols-3 xl:grid-cols-4 2xl:grid-cols-5">
          {list.map((p) => (
            <ProductCard
              key={p.id}
              product={p}
              selected={selected.has(p.id)}
              onSelect={(v) =>
                setSelected((s) => {
                  const n = new Set(s);
                  if (v) n.add(p.id);
                  else n.delete(p.id);
                  return n;
                })
              }
              onRetry={() => retry.mutate(p.id)}
            />
          ))}
        </div>
      ) : (
        <EmptyState icon={PackageIcon} title="No products here" description="Start an extraction to see products appear." action={<Button asChild variant="brand"><Link href="/new">New extraction</Link></Button>} />
      )}
    </>
  );
}
