"use client";
import { motion } from "framer-motion";
import Link from "next/link";
import { FilmIcon, ImagesIcon, LayersIcon, RotateCwIcon } from "lucide-react";
import { StatusBadge, Thumb } from "@/components/common";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import type { ProductSummary } from "@/lib/types";
import { cn, formatPrice } from "@/lib/utils";

export function ProductCard({
  product: p,
  selected,
  onSelect,
  onRetry,
}: {
  product: ProductSummary;
  selected?: boolean;
  onSelect?: (v: boolean) => void;
  onRetry?: () => void;
}) {
  const busy = p.status === "processing" || p.status === "queued" || p.status === "pending";
  return (
    <motion.div layout initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} className={cn("group relative overflow-hidden rounded-xl border bg-white shadow-xs transition-shadow hover:shadow-lg", selected && "ring-2 ring-brand ring-offset-2")}>
      <Link href={`/products/${p.id}`} className="block">
        <Thumb assetId={p.primary_asset_id} className={cn("aspect-square checkerboard", busy && "animate-pulse")} imgClassName="p-3 transition-transform duration-300 group-hover:scale-[1.03]" />
      </Link>
      {onSelect && (
        <div className="absolute left-3 top-3">
          <Checkbox checked={!!selected} onCheckedChange={(v) => onSelect(!!v)} className={cn("size-5 bg-white shadow", !selected && "opacity-0 group-hover:opacity-100")} />
        </div>
      )}
      <div className="absolute right-3 top-3">
        <StatusBadge status={p.status} className="shadow-sm" />
      </div>
      <div className="space-y-2 border-t p-3">
        <Link href={`/products/${p.id}`} className="line-clamp-2 min-h-10 text-sm font-medium leading-5 hover:text-brand">
          {p.title || (busy ? "Extracting…" : p.error_message ? "Extraction failed" : p.asin)}
        </Link>
        <div className="flex items-baseline justify-between gap-2">
          <div className="flex items-baseline gap-1.5">
            <span className="font-semibold">{formatPrice(p.price_current, p.currency, p.price_text)}</span>
            {p.price_original && <span className="text-xs text-muted-foreground line-through">{formatPrice(p.price_original, p.currency, p.price_original_text)}</span>}
          </div>
          <span className="font-mono text-[11px] text-muted-foreground">
            {p.marketplace} · {p.asin}
          </span>
        </div>
        {p.status === "failed" ? (
          <div className="flex items-start justify-between gap-2">
            <p className="line-clamp-2 text-xs text-red-600" title={p.error_message ?? ""}>
              {p.error_message}
            </p>
            {onRetry && (
              <Button size="sm" variant="outline" onClick={onRetry}>
                <RotateCwIcon /> Retry
              </Button>
            )}
          </div>
        ) : (
          <div className="flex items-center gap-3 text-xs text-muted-foreground">
            <span className="flex items-center gap-1" title="Images">
              <ImagesIcon className="size-3.5" /> {p.image_count}
            </span>
            <span className="flex items-center gap-1" title="A+ content images">
              <LayersIcon className="size-3.5" /> {p.aplus_count}
            </span>
            <span className="flex items-center gap-1" title="Videos">
              <FilmIcon className="size-3.5" /> {p.video_count}
            </span>
            {p.brand && <span className="ml-auto truncate">{p.brand}</span>}
          </div>
        )}
      </div>
    </motion.div>
  );
}
