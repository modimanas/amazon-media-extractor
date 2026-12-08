"use client";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useMemo, useRef } from "react";
import {
  AlertTriangleIcon, ArrowLeftIcon, CopyIcon, DownloadIcon, ExternalLinkIcon, FileTextIcon, FilmIcon, ImagesIcon, InfoIcon, LayersIcon,
  LayoutGridIcon, Loader2Icon, MoreHorizontalIcon, RotateCwIcon, Trash2Icon,
} from "lucide-react";
import { toast } from "sonner";
import { StatusBadge, Thumb } from "@/components/common";
import { GalleryBoard, type GalleryActions } from "@/components/gallery/gallery-board";
import { VideoCard } from "@/components/video-card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuSeparator, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { Skeleton } from "@/components/ui/skeleton";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { api } from "@/lib/api";
import type { Asset, Category, ProductDetail } from "@/lib/types";
import { useExport } from "@/lib/use-export";
import { formatBytes, formatPrice, mergeSubsetOrder, timeAgo } from "@/lib/utils";

export default function ProductWorkspace() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const qc = useQueryClient();
  const key = ["product", id];
  const { run, busy } = useExport();
  const q = useQuery({
    queryKey: key,
    queryFn: () => api.product(id),
    refetchInterval: (query) => (query.state.data && ["queued", "processing", "pending"].includes(query.state.data.status) ? 2000 : false),
  });
  const p = q.data;

  const patchLocal = (fn: (p: ProductDetail) => ProductDetail) => qc.setQueryData<ProductDetail>(key, (old) => (old ? fn(old) : old));
  const onErr = (e: Error) => {
    toast.error(`Could not save: ${e.message}`);
    qc.invalidateQueries({ queryKey: key });
  };
  const saveTimer = useRef<ReturnType<typeof setTimeout> | null>(null);

  const reorder = useMutation({ mutationFn: (ids: string[]) => api.reorder(id, ids), onError: onErr, onSuccess: () => toast.success("Order saved", { duration: 1200 }) });
  const actions: GalleryActions = {
    onReorder: (subsetOrder) => {
      if (!p) return;
      const all = p.assets.filter((a) => a.kind === "image").map((a) => a.id);
      const full = mergeSubsetOrder(all, subsetOrder);
      patchLocal((old) => {
        const pos = new Map(full.map((x, i) => [x, i]));
        return { ...old, assets: [...old.assets].map((a) => (pos.has(a.id) ? { ...a, position: pos.get(a.id)! } : a)).sort((a, b) => a.position - b.position) };
      });
      if (saveTimer.current) clearTimeout(saveTimer.current);
      saveTimer.current = setTimeout(() => reorder.mutate(full), 500); // auto-save
    },
    onMove: (ids, category: Category) => {
      patchLocal((old) => ({ ...old, assets: old.assets.map((a) => (ids.includes(a.id) ? { ...a, category } : a)) }));
      api.bulkAssets(ids, "move", category).catch(onErr);
    },
    onSetSelected: (ids, selected) => {
      patchLocal((old) => ({ ...old, assets: old.assets.map((a) => (ids.includes(a.id) ? { ...a, selected } : a)) }));
      api.bulkAssets(ids, selected ? "select" : "deselect").then(() => toast.success(selected ? "Included in export" : "Removed from export", { duration: 1200 })).catch(onErr);
    },
    onRename: (assetId, name) => {
      api.patchAsset(assetId, { custom_name: name }).then((a) => {
        patchLocal((old) => ({ ...old, assets: old.assets.map((x) => (x.id === assetId ? a : x)) }));
        toast.success("Renamed");
      }).catch(onErr);
    },
    onSetPrimary: (asset: Asset) => {
      patchLocal((old) => ({ ...old, primary_asset_id: asset.id }));
      api.setPrimary(id, asset.id).then(() => {
        toast.success("Primary image updated");
        qc.invalidateQueries({ queryKey: ["products"] });
      }).catch(onErr);
    },
  };

  const retry = useMutation({ mutationFn: () => api.retryProduct(id), onSuccess: () => qc.invalidateQueries({ queryKey: key }), onError: (e: Error) => toast.error(e.message) });
  const del = useMutation({
    mutationFn: () => api.deleteProduct(id),
    onSuccess: () => {
      toast.success("Product deleted");
      qc.invalidateQueries({ queryKey: ["products"] });
      router.push("/products");
    },
  });

  const groups = useMemo(() => {
    const assets = p?.assets ?? [];
    const images = assets.filter((a) => a.kind === "image" && a.status === "downloaded");
    return {
      all: images.filter((a) => !a.duplicate_of_id),
      allWithDupes: images,
      gallery: images.filter((a) => a.section === "gallery" && !a.duplicate_of_id),
      aplus: images.filter((a) => (a.section === "aplus" || a.section === "brand_story") && !a.duplicate_of_id),
      description: images.filter((a) => a.section === "description" && !a.duplicate_of_id),
      videos: assets.filter((a) => a.kind === "video"),
      failed: assets.filter((a) => a.status === "failed"),
      duplicates: images.filter((a) => a.duplicate_of_id),
    };
  }, [p]);

  if (q.isLoading) return <Skeleton className="h-96" />;
  if (!p) return <div className="text-sm text-muted-foreground">Product not found.</div>;
  const busyStatus = ["queued", "processing", "pending"].includes(p.status);
  const exportName = p.asin;

  return (
    <>
      <Link href="/products" className="mb-3 inline-flex items-center gap-1 text-sm text-muted-foreground hover:text-foreground">
        <ArrowLeftIcon className="size-3.5" /> My products
      </Link>
      <div className="mb-6 flex flex-col gap-5 rounded-2xl border bg-white p-4 shadow-xs md:flex-row md:items-center">
        <Thumb assetId={p.primary_asset_id} className="size-28 shrink-0 rounded-xl border checkerboard" imgClassName="p-2" />
        <div className="min-w-0 flex-1 space-y-2">
          <div className="flex flex-wrap items-center gap-2">
            <StatusBadge status={p.status} />
            <Badge variant="outline">{p.marketplace}</Badge>
            <span className="font-mono text-xs text-muted-foreground">ASIN {p.asin}</span>
            {p.brand && <span className="text-xs text-muted-foreground">· {p.brand}</span>}
          </div>
          <h1 className="line-clamp-2 text-lg font-semibold leading-snug">{p.title || (busyStatus ? "Extracting product…" : p.asin)}</h1>
          <div className="flex flex-wrap items-baseline gap-x-4 gap-y-1 text-sm">
            <span className="text-xl font-semibold">{formatPrice(p.price_current, p.currency, p.price_text)}</span>
            {p.price_original && <span className="text-muted-foreground line-through">{formatPrice(p.price_original, p.currency, p.price_original_text)}</span>}
            <span className="text-muted-foreground">
              {groups.all.length} images · {groups.aplus.length} A+ · {groups.videos.length} videos
            </span>
          </div>
        </div>
        <div className="flex flex-wrap gap-2 md:flex-col md:items-stretch">
          <Button variant="brand" disabled={busy || busyStatus} onClick={() => run({ preset: "full_catalog", product_ids: [id], master: false }, "Building product ZIP")}>
            {busy ? <Loader2Icon className="animate-spin" /> : <DownloadIcon />} Download product ZIP
          </Button>
          <div className="flex gap-2">
            <Button variant="outline" className="flex-1" asChild>
              <a href={p.url} target="_blank" rel="noreferrer">
                <ExternalLinkIcon /> Amazon
              </a>
            </Button>
            <DropdownMenu>
              <DropdownMenuTrigger asChild>
                <Button variant="outline" size="icon">
                  <MoreHorizontalIcon />
                </Button>
              </DropdownMenuTrigger>
              <DropdownMenuContent align="end">
                <DropdownMenuItem onSelect={() => run({ preset: "product_images", product_ids: [id] }, "Zipping images")}>
                  <ImagesIcon /> Download all images
                </DropdownMenuItem>
                <DropdownMenuItem onSelect={() => run({ preset: "aplus_images", product_ids: [id] }, "Zipping A+ images")}>
                  <LayersIcon /> Download A+ images
                </DropdownMenuItem>
                <DropdownMenuItem onSelect={() => run({ preset: "product_videos", product_ids: [id] }, "Zipping videos")}>
                  <FilmIcon /> Download videos
                </DropdownMenuItem>
                <DropdownMenuSeparator />
                <DropdownMenuItem onSelect={() => retry.mutate()} disabled={busyStatus}>
                  <RotateCwIcon /> Re-extract product
                </DropdownMenuItem>
                <DropdownMenuItem onSelect={() => confirm("Delete this product and its files?") && del.mutate()} className="text-red-600">
                  <Trash2Icon /> Delete product
                </DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenu>
          </div>
        </div>
      </div>

      {p.status === "failed" && (
        <div className="mb-6 flex items-start gap-3 rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-800">
          <AlertTriangleIcon className="mt-0.5 size-4 shrink-0" />
          <div className="flex-1">
            <div className="font-medium">Extraction failed ({p.error_code})</div>
            <div>{p.error_message}</div>
          </div>
          <Button size="sm" variant="outline" onClick={() => retry.mutate()}>
            <RotateCwIcon /> Retry
          </Button>
        </div>
      )}

      <Tabs defaultValue="all">
        <TabsList>
          <TabsTrigger value="all">
            <ImagesIcon /> All Images <span className="text-xs opacity-60">{groups.all.length}</span>
          </TabsTrigger>
          <TabsTrigger value="gallery">
            <LayoutGridIcon /> Product Gallery <span className="text-xs opacity-60">{groups.gallery.length}</span>
          </TabsTrigger>
          <TabsTrigger value="aplus">
            <LayersIcon /> A+ Content <span className="text-xs opacity-60">{groups.aplus.length}</span>
          </TabsTrigger>
          <TabsTrigger value="videos">
            <FilmIcon /> Videos <span className="text-xs opacity-60">{groups.videos.length}</span>
          </TabsTrigger>
          <TabsTrigger value="description">
            <FileTextIcon /> Product Description <span className="text-xs opacity-60">{groups.description.length}</span>
          </TabsTrigger>
          <TabsTrigger value="info">
            <InfoIcon /> Product Information
          </TabsTrigger>
        </TabsList>

        <TabsContent value="all">
          <GalleryBoard assets={groups.all} primaryId={p.primary_asset_id} sortable actions={actions} exportName={exportName} />
        </TabsContent>
        <TabsContent value="gallery">
          <GalleryBoard assets={groups.gallery} primaryId={p.primary_asset_id} sortable actions={actions} exportName={exportName} emptyText="No product gallery images were found." />
        </TabsContent>
        <TabsContent value="aplus">
          {groups.description.length > 0 && <p className="mb-3 text-xs text-muted-foreground">Includes A+ modules and brand story images. Product description images are shown separately in the Product Description tab.</p>}
          <GalleryBoard assets={groups.aplus} primaryId={p.primary_asset_id} sortable actions={actions} exportName={`${exportName}_A+`} emptyText="This product has no A+ Content images on its public page." />
        </TabsContent>
        <TabsContent value="videos">
          {groups.videos.length ? (
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
              {groups.videos.map((v) => (
                <VideoCard key={v.id} video={v} />
              ))}
            </div>
          ) : (
            <div className="rounded-xl border border-dashed bg-white py-16 text-center text-sm text-muted-foreground">No publicly accessible videos were found for this product.</div>
          )}
        </TabsContent>
        <TabsContent value="description">
          <DescriptionTab
            p={p}
            images={groups.description}
            primaryId={p.primary_asset_id}
            actions={actions}
            exportName={exportName}
            onDownload={() => run({ preset: "descriptions", product_ids: [id], master: false }, "Preparing description")}
          />
        </TabsContent>
        <TabsContent value="info">
          <InfoTab p={p} failed={groups.failed} duplicates={groups.duplicates.length} />
        </TabsContent>
      </Tabs>
    </>
  );
}

function copy(text: string, what: string) {
  navigator.clipboard.writeText(text).then(() => toast.success(`${what} copied`));
}

function DescriptionTab({
  p, images, primaryId, actions, exportName, onDownload,
}: {
  p: ProductDetail;
  images: Asset[];
  primaryId: string | null;
  actions: GalleryActions;
  exportName: string;
  onDownload: () => void;
}) {
  const full = [p.title, "", ...(p.bullets.length ? ["About this item", ...p.bullets.map((b) => `- ${b}`), ""] : []), p.description ?? ""].join("\n");
  return (
    <div className="grid gap-5 lg:grid-cols-[1fr_320px]">
      <div className="space-y-5">
        <section>
          <h2 className="mb-2 text-base font-semibold">Product description images</h2>
          <GalleryBoard
            assets={images}
            primaryId={primaryId}
            actions={actions}
            exportName={`${exportName}_Description`}
            emptyText="No images embedded in the product description were found."
          />
        </section>
        <Card>
          <CardHeader className="flex-row items-center justify-between">
            <CardTitle className="text-base">About this item</CardTitle>
            {p.bullets.length > 0 && (
              <Button size="sm" variant="ghost" onClick={() => copy(p.bullets.join("\n"), "Bullet points")}>
                <CopyIcon /> Copy
              </Button>
            )}
          </CardHeader>
          <CardContent>
            {p.bullets.length ? (
              <ul className="list-disc space-y-2 pl-5 text-sm leading-relaxed">
                {p.bullets.map((b, i) => (
                  <li key={i}>{b}</li>
                ))}
              </ul>
            ) : (
              <p className="text-sm text-muted-foreground">No bullet points on this product page.</p>
            )}
          </CardContent>
        </Card>
        <Card>
          <CardHeader className="flex-row items-center justify-between">
            <CardTitle className="text-base">Product description</CardTitle>
            {p.description && (
              <Button size="sm" variant="ghost" onClick={() => copy(p.description!, "Description")}>
                <CopyIcon /> Copy
              </Button>
            )}
          </CardHeader>
          <CardContent>
            {p.description ? (
              <div className="whitespace-pre-line text-sm leading-relaxed">{p.description}</div>
            ) : (
              <p className="text-sm text-muted-foreground">No text description on this page. Many brands use A+ Content images instead (see the A+ Content tab).</p>
            )}
          </CardContent>
        </Card>
      </div>
      <Card className="h-fit">
        <CardContent className="space-y-3 p-5">
          <Button className="w-full" variant="outline" onClick={() => copy(full, "Title, bullets and description")}>
            <CopyIcon /> Copy everything
          </Button>
          <Button className="w-full" variant="outline" onClick={onDownload}>
            <DownloadIcon /> Download description.txt + product.json
          </Button>
        </CardContent>
      </Card>
    </div>
  );
}

function InfoTab({ p, failed, duplicates }: { p: ProductDetail; failed: Asset[]; duplicates: number }) {
  const rows: [string, React.ReactNode][] = [
    ["Product title", p.title ?? "–"],
    ["ASIN", <span key="a" className="font-mono">{p.asin}</span>],
    ["Brand", p.brand ?? "–"],
    ["Marketplace", `${p.marketplace} (${p.domain})`],
    ["Product URL", <a key="u" href={p.url} target="_blank" rel="noreferrer" className="break-all text-brand hover:underline">{p.url}</a>],
    ["Current price", formatPrice(p.price_current, p.currency, p.price_text)],
    ["Original price", p.price_original ? formatPrice(p.price_original, p.currency, p.price_original_text) : "–"],
    ["Currency", p.currency ?? "–"],
    ["Images", `${p.gallery_count} gallery · ${p.aplus_count} A+ / brand story · ${p.description_image_count} description`],
    ["Videos", String(p.video_count)],
    ["Duplicates detected", String(duplicates)],
    ["Data source", p.data_source ?? "–"],
    ["Extracted", p.extracted_at ? `${new Date(p.extracted_at).toLocaleString()} (${timeAgo(p.extracted_at)})` : "–"],
    ["Attempts", String(p.attempts)],
  ];
  return (
    <div className="grid gap-5 lg:grid-cols-[1fr_380px]">
      <Card>
        <CardContent className="p-0">
          <dl className="divide-y">
            {rows.map(([k, v]) => (
              <div key={k} className="grid grid-cols-[160px_1fr] gap-4 px-5 py-3 text-sm">
                <dt className="text-muted-foreground">{k}</dt>
                <dd>{v}</dd>
              </div>
            ))}
          </dl>
        </CardContent>
      </Card>
      <div className="space-y-5">
        {p.warnings.length > 0 && (
          <Card>
            <CardHeader>
              <CardTitle className="text-base">Notes from extraction</CardTitle>
            </CardHeader>
            <CardContent>
              <ul className="space-y-2 text-sm text-muted-foreground">
                {p.warnings.map((w, i) => (
                  <li key={i} className="flex gap-2">
                    <AlertTriangleIcon className="mt-0.5 size-3.5 shrink-0 text-amber-500" /> {w}
                  </li>
                ))}
              </ul>
            </CardContent>
          </Card>
        )}
        {failed.length > 0 && (
          <Card>
            <CardHeader>
              <CardTitle className="text-base">Unavailable assets ({failed.length})</CardTitle>
            </CardHeader>
            <CardContent className="space-y-2">
              <p className="text-xs text-muted-foreground">Referenced on the page but could not be downloaded. They are not counted as extracted.</p>
              {failed.map((a) => (
                <div key={a.id} className="rounded-lg bg-zinc-50 p-2 text-xs">
                  <div className="break-all font-mono">{a.original_url}</div>
                  <div className="text-muted-foreground">{a.error}</div>
                </div>
              ))}
            </CardContent>
          </Card>
        )}
        <Card>
          <CardContent className="p-5 text-xs text-muted-foreground">
            Image files are stored at their original resolution ({formatBytes(p.assets.reduce((s, a) => s + (a.bytes || 0), 0))} total for this product).
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
