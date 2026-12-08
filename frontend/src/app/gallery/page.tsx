"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useMemo, useState } from "react";
import { FilmIcon, ImagesIcon, LayoutGridIcon, LayersIcon } from "lucide-react";
import { toast } from "sonner";
import { EmptyState, PageHeader } from "@/components/common";
import { GalleryBoard, type GalleryActions } from "@/components/gallery/gallery-board";
import { VideoCard } from "@/components/video-card";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { api } from "@/lib/api";
import type { Asset } from "@/lib/types";

export default function GalleryPage() {
  const [productId, setProductId] = useState("");
  const qc = useQueryClient();
  const products = useQuery({ queryKey: ["products", "all", ""], queryFn: () => api.products() });
  const assets = useQuery({ queryKey: ["assets", "image", productId], queryFn: () => api.assets({ kind: "image", product_id: productId || undefined }) });
  const videos = useQuery({
    queryKey: ["assets", "video", productId],
    queryFn: () => api.assets({ kind: "video", product_id: productId }),
    enabled: Boolean(productId),
  });
  const names = useMemo(() => new Map((products.data ?? []).map((p) => [p.id, p.asin])), [products.data]);
  const galleryImages = useMemo(() => (assets.data ?? []).filter((a) => a.section === "gallery"), [assets.data]);
  const aplusImages = useMemo(() => (assets.data ?? []).filter((a) => a.section === "aplus" || a.section === "brand_story"), [assets.data]);
  const selectedProduct = products.data?.find((p) => p.id === productId);

  const update = (ids: string[], patch: Partial<Asset>) =>
    qc.setQueryData<Asset[]>(["assets", "image", productId], (old) => old?.map((a) => (ids.includes(a.id) ? { ...a, ...patch } : a)));
  const err = (e: Error) => (toast.error(e.message), qc.invalidateQueries({ queryKey: ["assets"] }));
  const actions: GalleryActions = {
    onMove: (ids, category) => (update(ids, { category }), api.bulkAssets(ids, "move", category).catch(err)),
    onSetSelected: (ids, selected) => (update(ids, { selected }), api.bulkAssets(ids, selected ? "select" : "deselect").catch(err)),
    onRename: (id, name) => api.patchAsset(id, { custom_name: name }).then((a) => update([id], a)).catch(err),
  };

  return (
    <>
      <PageHeader
        title="Image gallery"
        description="Every image across your products. Filter by category, select and download in bulk. Reorder images inside each product."
        actions={
          <select value={productId} onChange={(e) => setProductId(e.target.value)} className="h-9 rounded-lg border bg-white px-3 text-sm shadow-xs">
            <option value="">All products</option>
            {(products.data ?? []).filter((p) => p.image_count > 0 || p.video_count > 0).map((p) => (
              <option key={p.id} value={p.id}>
                {p.asin} · {(p.title ?? "").slice(0, 50)}
              </option>
            ))}
          </select>
        }
      />
      {assets.isLoading || (productId && videos.isLoading) ? (
        <div className="columns-2 gap-4 sm:columns-4">{Array.from({ length: 12 }).map((_, i) => <Skeleton key={i} className="mb-4 h-48" />)}</div>
      ) : productId ? (
        <Tabs key={productId} defaultValue="all">
          <TabsList>
            <TabsTrigger value="all">
              <ImagesIcon /> All Images <span className="text-xs opacity-60">{assets.data?.length ?? 0}</span>
            </TabsTrigger>
            <TabsTrigger value="gallery">
              <LayoutGridIcon /> Product Gallery <span className="text-xs opacity-60">{galleryImages.length}</span>
            </TabsTrigger>
            <TabsTrigger value="aplus">
              <LayersIcon /> A+ Content <span className="text-xs opacity-60">{aplusImages.length}</span>
            </TabsTrigger>
            <TabsTrigger value="videos">
              <FilmIcon /> Videos <span className="text-xs opacity-60">{videos.data?.length ?? 0}</span>
            </TabsTrigger>
          </TabsList>
          <TabsContent value="all">
            <GalleryBoard
              assets={assets.data ?? []}
              actions={actions}
              productLabel={(a) => names.get(a.product_id)}
              exportName={selectedProduct?.asin ?? "Gallery"}
              emptyText="No images were found for this product."
            />
          </TabsContent>
          <TabsContent value="gallery">
            <GalleryBoard assets={galleryImages} actions={actions} exportName={`${selectedProduct?.asin ?? "Product"}_Gallery`} emptyText="No product gallery images were found." />
          </TabsContent>
          <TabsContent value="aplus">
            <GalleryBoard assets={aplusImages} actions={actions} exportName={`${selectedProduct?.asin ?? "Product"}_A+`} emptyText="No A+ content images were found." />
          </TabsContent>
          <TabsContent value="videos">
            {videos.data?.length ? (
              <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
                {videos.data.map((video) => <VideoCard key={video.id} video={video} productLabel={names.get(video.product_id)} />)}
              </div>
            ) : (
              <div className="rounded-xl border border-dashed bg-white py-16 text-center text-sm text-muted-foreground">No videos were found for this product.</div>
            )}
          </TabsContent>
        </Tabs>
      ) : assets.data?.length ? (
        <GalleryBoard assets={assets.data} showCategoryBar actions={actions} productLabel={(a) => names.get(a.product_id)} exportName="Gallery" />
      ) : (
        <EmptyState icon={ImagesIcon} title="No images yet" description="Images appear here after products are extracted." action={<Button asChild variant="brand"><Link href="/new">New extraction</Link></Button>} />
      )}
    </>
  );
}
