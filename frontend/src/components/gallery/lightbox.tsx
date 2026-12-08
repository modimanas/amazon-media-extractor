"use client";
import { AnimatePresence, motion } from "framer-motion";
import { ChevronLeftIcon, ChevronRightIcon, DownloadIcon, ExternalLinkIcon, MinusIcon, PlusIcon, StarIcon, XIcon } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { media } from "@/lib/api";
import { CATEGORY_LABELS, type Asset } from "@/lib/types";
import { formatBytes } from "@/lib/utils";

export function Lightbox({
  assets,
  index,
  onClose,
  onIndex,
  primaryId,
  onSetPrimary,
}: {
  assets: Asset[];
  index: number | null;
  onClose: () => void;
  onIndex: (i: number) => void;
  primaryId?: string | null;
  onSetPrimary?: (a: Asset) => void;
}) {
  const [zoom, setZoom] = useState(1);
  const [pan, setPan] = useState({ x: 0, y: 0 });
  const drag = useRef<{ x: number; y: number; px: number; py: number } | null>(null);
  const asset = index !== null ? assets[index] : null;

  const reset = () => {
    setZoom(1);
    setPan({ x: 0, y: 0 });
  };
  const go = useCallback(
    (d: number) => {
      if (index === null || !assets.length) return;
      reset();
      onIndex((index + d + assets.length) % assets.length);
    },
    [index, assets.length, onIndex],
  );

  useEffect(() => {
    if (index === null) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
      if (e.key === "ArrowRight") go(1);
      if (e.key === "ArrowLeft") go(-1);
      if (e.key === "+" || e.key === "=") setZoom((z) => Math.min(8, z * 1.25));
      if (e.key === "-") setZoom((z) => Math.max(1, z / 1.25));
      if (e.key === "0") reset();
    };
    window.addEventListener("keydown", onKey);
    document.body.style.overflow = "hidden";
    return () => {
      window.removeEventListener("keydown", onKey);
      document.body.style.overflow = "";
    };
  }, [index, go, onClose]);

  return (
    <AnimatePresence>
      {asset && (
        <motion.div
          className="fixed inset-0 z-[70] flex flex-col bg-zinc-950/95 text-white"
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
        >
          <div className="flex items-center justify-between gap-4 px-4 py-3 text-sm">
            <div className="min-w-0">
              <div className="truncate font-medium">{asset.custom_name || asset.meta.alt || CATEGORY_LABELS[asset.category]}</div>
              <div className="text-xs text-zinc-400">
                {index! + 1} / {assets.length} · {asset.width}×{asset.height}px · {formatBytes(asset.bytes)} · {CATEGORY_LABELS[asset.category]}
                {asset.id === primaryId && " · Primary image"}
              </div>
            </div>
            <div className="flex items-center gap-1">
              <Button size="icon-sm" variant="ghost" className="text-white hover:bg-white/10 hover:text-white" onClick={() => setZoom((z) => Math.max(1, z / 1.25))} aria-label="Zoom out">
                <MinusIcon />
              </Button>
              <button className="w-14 text-center text-xs tabular-nums text-zinc-300 cursor-pointer" onClick={reset}>
                {Math.round(zoom * 100)}%
              </button>
              <Button size="icon-sm" variant="ghost" className="text-white hover:bg-white/10 hover:text-white" onClick={() => setZoom((z) => Math.min(8, z * 1.25))} aria-label="Zoom in">
                <PlusIcon />
              </Button>
              {onSetPrimary && asset.kind === "image" && (
                <Button size="sm" variant="ghost" className="text-white hover:bg-white/10 hover:text-white" onClick={() => onSetPrimary(asset)} disabled={asset.id === primaryId}>
                  <StarIcon className={asset.id === primaryId ? "fill-amber-400 text-amber-400" : ""} /> Primary
                </Button>
              )}
              <Button size="icon-sm" variant="ghost" className="text-white hover:bg-white/10 hover:text-white" asChild>
                <a href={asset.original_url} target="_blank" rel="noreferrer" aria-label="Open source URL">
                  <ExternalLinkIcon />
                </a>
              </Button>
              <Button size="icon-sm" variant="ghost" className="text-white hover:bg-white/10 hover:text-white" asChild>
                <a href={media.download(asset.id)} aria-label="Download">
                  <DownloadIcon />
                </a>
              </Button>
              <Button size="icon-sm" variant="ghost" className="text-white hover:bg-white/10 hover:text-white" onClick={onClose} aria-label="Close">
                <XIcon />
              </Button>
            </div>
          </div>
          <div
            className="relative flex-1 overflow-hidden select-none"
            onWheel={(e) => {
              const next = Math.min(8, Math.max(1, zoom * (e.deltaY < 0 ? 1.12 : 1 / 1.12)));
              setZoom(next);
              if (next === 1) setPan({ x: 0, y: 0 });
            }}
            onPointerDown={(e) => {
              if (zoom === 1) return;
              (e.target as HTMLElement).setPointerCapture(e.pointerId);
              drag.current = { x: e.clientX, y: e.clientY, px: pan.x, py: pan.y };
            }}
            onPointerMove={(e) => {
              if (!drag.current) return;
              setPan({ x: drag.current.px + (e.clientX - drag.current.x), y: drag.current.py + (e.clientY - drag.current.y) });
            }}
            onPointerUp={() => (drag.current = null)}
            onDoubleClick={() => (zoom > 1 ? reset() : setZoom(2.5))}
            style={{ cursor: zoom > 1 ? "grab" : "zoom-in" }}
          >
            <motion.img
              key={asset.id}
              src={media.file(asset.id)}
              alt=""
              draggable={false}
              initial={{ opacity: 0, scale: 0.98 }}
              animate={{ opacity: 1, scale: 1 }}
              className="absolute inset-0 m-auto max-h-full max-w-full object-contain p-4"
              style={{ transform: `translate(${pan.x}px, ${pan.y}px) scale(${zoom})`, transition: drag.current ? "none" : "transform 120ms ease-out" }}
            />
            {assets.length > 1 && (
              <>
                <button onClick={() => go(-1)} className="absolute left-3 top-1/2 -translate-y-1/2 rounded-full bg-white/10 p-2.5 hover:bg-white/20 cursor-pointer" aria-label="Previous">
                  <ChevronLeftIcon className="size-5" />
                </button>
                <button onClick={() => go(1)} className="absolute right-3 top-1/2 -translate-y-1/2 rounded-full bg-white/10 p-2.5 hover:bg-white/20 cursor-pointer" aria-label="Next">
                  <ChevronRightIcon className="size-5" />
                </button>
              </>
            )}
          </div>
          <div className="flex gap-2 overflow-x-auto px-4 py-3">
            {assets.map((a, i) => (
              <button
                key={a.id}
                onClick={() => {
                  reset();
                  onIndex(i);
                }}
                className={`h-14 w-14 shrink-0 overflow-hidden rounded-md bg-white ring-2 cursor-pointer ${i === index ? "ring-indigo-400" : "ring-transparent opacity-60 hover:opacity-100"}`}
              >
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img src={media.thumb(a.id)} alt="" className="h-full w-full object-contain" />
              </button>
            ))}
          </div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}
