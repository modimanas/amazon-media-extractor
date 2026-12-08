"use client";
import { motion } from "framer-motion";
import { AlertTriangleIcon, CheckCircle2Icon, CircleDashedIcon, Loader2Icon, XCircleIcon } from "lucide-react";
import { ImageOffIcon } from "lucide-react";
import { useState } from "react";
import { Badge } from "@/components/ui/badge";
import { media } from "@/lib/api";
import type { ProductStatus } from "@/lib/types";
import { cn } from "@/lib/utils";

export function PageHeader({ title, description, actions }: { title: string; description?: React.ReactNode; actions?: React.ReactNode }) {
  return (
    <div className="mb-6 flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
        {description && <p className="mt-1 text-sm text-muted-foreground">{description}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

const STATUS: Record<ProductStatus, { label: string; variant: "success" | "warning" | "danger" | "info" | "secondary"; icon: React.ElementType }> = {
  completed: { label: "Completed", variant: "success", icon: CheckCircle2Icon },
  partial: { label: "Partial", variant: "warning", icon: AlertTriangleIcon },
  failed: { label: "Failed", variant: "danger", icon: XCircleIcon },
  processing: { label: "Processing", variant: "info", icon: Loader2Icon },
  queued: { label: "Queued", variant: "secondary", icon: CircleDashedIcon },
  pending: { label: "Pending", variant: "secondary", icon: CircleDashedIcon },
};

export function StatusBadge({ status, className }: { status: ProductStatus; className?: string }) {
  const s = STATUS[status] ?? STATUS.pending;
  const Icon = s.icon;
  return (
    <Badge variant={s.variant} className={className}>
      <Icon className={cn(status === "processing" && "animate-spin")} />
      {s.label}
    </Badge>
  );
}

export function Thumb({ assetId, alt, className, imgClassName }: { assetId?: string | null; alt?: string; className?: string; imgClassName?: string }) {
  const [failed, setFailed] = useState(false);
  return (
    <div className={cn("relative overflow-hidden bg-zinc-50", className)}>
      {assetId && !failed ? (
        // eslint-disable-next-line @next/next/no-img-element
        <img src={media.thumb(assetId)} alt={alt ?? ""} loading="lazy" onError={() => setFailed(true)} className={cn("h-full w-full object-contain", imgClassName)} />
      ) : (
        <div className="grid h-full w-full place-items-center text-zinc-300">
          <ImageOffIcon className="size-6" />
        </div>
      )}
    </div>
  );
}

export function EmptyState({ icon: Icon, title, description, action }: { icon: React.ElementType; title: string; description?: string; action?: React.ReactNode }) {
  return (
    <motion.div initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} className="flex flex-col items-center justify-center rounded-xl border border-dashed bg-white px-6 py-16 text-center">
      <div className="mb-4 grid size-12 place-items-center rounded-xl bg-brand-soft text-brand">
        <Icon className="size-6" />
      </div>
      <h3 className="font-semibold">{title}</h3>
      {description && <p className="mt-1 max-w-md text-sm text-muted-foreground">{description}</p>}
      {action && <div className="mt-5">{action}</div>}
    </motion.div>
  );
}

export function StatCard({ label, value, icon: Icon, tone = "zinc" }: { label: string; value: number | string; icon: React.ElementType; tone?: "zinc" | "emerald" | "red" | "indigo" | "violet" }) {
  const tones = {
    zinc: "bg-zinc-100 text-zinc-600",
    emerald: "bg-emerald-50 text-emerald-600",
    red: "bg-red-50 text-red-600",
    indigo: "bg-indigo-50 text-indigo-600",
    violet: "bg-violet-50 text-violet-600",
  };
  return (
    <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} className="rounded-xl border bg-white p-4 shadow-xs">
      <div className="flex items-center justify-between">
        <span className="text-xs font-medium text-muted-foreground">{label}</span>
        <span className={cn("grid size-7 place-items-center rounded-lg", tones[tone])}>
          <Icon className="size-3.5" />
        </span>
      </div>
      <div className="mt-2 text-2xl font-semibold tabular-nums">{value}</div>
    </motion.div>
  );
}
