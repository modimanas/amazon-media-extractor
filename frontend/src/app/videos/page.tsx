"use client";
import { useQuery } from "@tanstack/react-query";
import { useMemo } from "react";
import { FilmIcon } from "lucide-react";
import { EmptyState, PageHeader } from "@/components/common";
import { VideoCard } from "@/components/video-card";
import { Skeleton } from "@/components/ui/skeleton";
import { api } from "@/lib/api";

export default function VideosPage() {
  const videos = useQuery({ queryKey: ["assets", "video"], queryFn: () => api.assets({ kind: "video" }) });
  const products = useQuery({ queryKey: ["products", "all", ""], queryFn: () => api.products() });
  const names = useMemo(() => new Map((products.data ?? []).map((p) => [p.id, `${p.asin} · ${p.title ?? ""}`])), [products.data]);
  const list = videos.data ?? [];
  const saved = list.filter((v) => v.status === "downloaded").length;

  return (
    <>
      <PageHeader
        title="Video library"
        description={`${list.length} videos found · ${saved} saved as files · ${list.length - saved} kept as URL + metadata (stream format or download not permitted)`}
      />
      {videos.isLoading ? (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">{Array.from({ length: 8 }).map((_, i) => <Skeleton key={i} className="aspect-video" />)}</div>
      ) : list.length ? (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
          {list.map((v) => (
            <VideoCard key={v.id} video={v} productLabel={names.get(v.product_id)} />
          ))}
        </div>
      ) : (
        <EmptyState icon={FilmIcon} title="No videos yet" description="Publicly accessible product videos appear here after extraction." />
      )}
    </>
  );
}
