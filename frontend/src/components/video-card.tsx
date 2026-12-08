"use client";
import { CopyIcon, DownloadIcon, ExternalLinkIcon, FilmIcon, PlayIcon } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogTitle } from "@/components/ui/dialog";
import { media } from "@/lib/api";
import type { Asset } from "@/lib/types";
import { formatBytes, formatDuration } from "@/lib/utils";

export function VideoCard({ video, productLabel }: { video: Asset; productLabel?: string }) {
  const [open, setOpen] = useState(false);
  const playable = video.status === "downloaded" && video.has_file;
  const title = video.custom_name || video.meta.title || "Product video";
  return (
    <div className="group overflow-hidden rounded-xl border bg-white shadow-xs transition-shadow hover:shadow-md">
      <button onClick={() => (playable ? setOpen(true) : window.open(video.original_url, "_blank", "noopener"))} className="relative block aspect-video w-full bg-zinc-900 cursor-pointer">
        {video.has_thumb ? (
          // eslint-disable-next-line @next/next/no-img-element
          <img src={media.thumb(video.id)} alt="" className="h-full w-full object-cover opacity-90" />
        ) : (
          <div className="grid h-full place-items-center text-zinc-600">
            <FilmIcon className="size-8" />
          </div>
        )}
        <span className="absolute inset-0 m-auto grid size-12 place-items-center rounded-full bg-white/90 text-zinc-900 shadow-lg transition-transform group-hover:scale-110">
          {playable ? <PlayIcon className="ml-0.5 size-5 fill-current" /> : <ExternalLinkIcon className="size-4" />}
        </span>
        {video.meta.duration_seconds ? (
          <span className="absolute bottom-2 right-2 rounded bg-black/70 px-1.5 py-0.5 text-[11px] font-medium text-white">{formatDuration(video.meta.duration_seconds)}</span>
        ) : null}
      </button>
      <div className="space-y-2 p-3">
        <div className="line-clamp-1 text-sm font-medium">{title}</div>
        <div className="flex flex-wrap items-center gap-1.5 text-xs text-muted-foreground">
          {playable ? <Badge variant="success">Saved file · {formatBytes(video.bytes)}</Badge> : <Badge variant="secondary">URL only</Badge>}
          {video.section === "aplus" && <Badge variant="info">A+ video</Badge>}
          {video.width && video.height ? <span>{video.width}×{video.height}</span> : null}
          {productLabel && <span className="truncate">{productLabel}</span>}
        </div>
        {video.error && <p className="line-clamp-2 text-xs text-muted-foreground" title={video.error}>{video.error}</p>}
        <div className="flex gap-1.5">
          {playable && (
            <Button size="sm" variant="outline" asChild>
              <a href={media.download(video.id)}>
                <DownloadIcon /> Download
              </a>
            </Button>
          )}
          <Button size="sm" variant="ghost" onClick={() => navigator.clipboard.writeText(video.original_url).then(() => toast.success("Video URL copied"))}>
            <CopyIcon /> URL
          </Button>
        </div>
      </div>
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent className="max-w-4xl sm:max-w-4xl p-0 overflow-hidden bg-black border-0">
          <DialogTitle className="sr-only">{title}</DialogTitle>
          {open && <video src={media.file(video.id)} controls autoPlay className="aspect-video w-full" poster={video.has_thumb ? media.thumb(video.id) : undefined} />}
        </DialogContent>
      </Dialog>
    </div>
  );
}
