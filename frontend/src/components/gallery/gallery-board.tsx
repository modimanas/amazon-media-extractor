"use client";
import {
  closestCenter, DndContext, DragOverlay, KeyboardSensor, PointerSensor, useDroppable, useSensor, useSensors,
  type DragEndEvent, type DragStartEvent,
} from "@dnd-kit/core";
import { arrayMove, rectSortingStrategy, SortableContext, sortableKeyboardCoordinates, useSortable } from "@dnd-kit/sortable";
import { CSS } from "@dnd-kit/utilities";
import { motion } from "framer-motion";
import {
  CheckIcon, CopyIcon, DownloadIcon, EyeIcon, EyeOffIcon, FolderInputIcon, GripVerticalIcon, LayoutGridIcon, LayoutPanelTopIcon,
  Maximize2Icon, MoreHorizontalIcon, PencilIcon, StarIcon,
} from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import {
  DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuLabel, DropdownMenuSeparator, DropdownMenuSub,
  DropdownMenuSubContent, DropdownMenuSubTrigger, DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Input } from "@/components/ui/input";
import { Tooltip } from "@/components/ui/tooltip";
import { media } from "@/lib/api";
import { CATEGORY_LABELS, CATEGORY_ORDER, type Asset, type Category } from "@/lib/types";
import { useExport } from "@/lib/use-export";
import { cn } from "@/lib/utils";
import { Lightbox } from "./lightbox";

export type Layout = "grid" | "masonry";

export interface GalleryActions {
  onReorder?: (orderedIds: string[]) => void;
  onMove?: (ids: string[], category: Category) => void;
  onSetSelected?: (ids: string[], selected: boolean) => void;
  onRename?: (id: string, name: string | null) => void;
  onSetPrimary?: (asset: Asset) => void;
}

function useLayoutPref(): [Layout, (l: Layout) => void] {
  const [layout, setLayout] = useState<Layout>("masonry");
  useEffect(() => {
    const v = window.localStorage.getItem("ame.layout");
    if (v === "grid" || v === "masonry") setLayout(v);
  }, []);
  return [layout, (l) => (setLayout(l), window.localStorage.setItem("ame.layout", l))];
}

function CategoryDrop({ category, count, active, onClick }: { category: Category; count: number; active: boolean; onClick: () => void }) {
  const { setNodeRef, isOver } = useDroppable({ id: `cat:${category}` });
  return (
    <button
      ref={setNodeRef}
      onClick={onClick}
      className={cn(
        "flex items-center gap-2 rounded-lg border px-3 py-1.5 text-xs font-medium transition-all cursor-pointer",
        active ? "border-brand bg-brand-soft text-brand" : "bg-white text-muted-foreground hover:text-foreground",
        isOver && "scale-105 border-brand bg-brand text-white shadow-md",
      )}
    >
      <FolderInputIcon className="size-3.5" />
      {CATEGORY_LABELS[category]}
      <span className="tabular-nums opacity-70">{count}</span>
    </button>
  );
}

interface TileProps {
  asset: Asset;
  selected: boolean;
  isPrimary: boolean;
  sortable: boolean;
  layout: Layout;
  showProduct?: string;
  onToggle: (e: React.MouseEvent | null) => void;
  onOpen: () => void;
  actions: GalleryActions;
  onRenameRequest: () => void;
}

function TileInner({ asset, selected, isPrimary, layout, onToggle, onOpen, actions, onRenameRequest, showProduct, dragHandle }: TileProps & { dragHandle?: React.ReactNode }) {
  const excluded = !asset.selected;
  return (
    <div
      className={cn(
        "group relative overflow-hidden rounded-xl border bg-white transition-shadow",
        selected ? "ring-2 ring-brand ring-offset-2" : "hover:shadow-md",
        layout === "masonry" ? "mb-4 break-inside-avoid" : "",
      )}
    >
      <button
        type="button"
        onClick={(e) => (e.shiftKey || e.metaKey || e.ctrlKey ? onToggle(e) : onOpen())}
        className={cn("block w-full cursor-zoom-in checkerboard", layout === "grid" && "aspect-square")}
      >
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img
          src={media.thumb(asset.id)}
          alt={asset.meta.alt || ""}
          loading="lazy"
          draggable={false}
          className={cn("w-full transition-opacity", layout === "grid" ? "h-full object-contain" : "h-auto", excluded && "opacity-40")}
          style={layout === "masonry" && asset.width && asset.height ? { aspectRatio: `${asset.width} / ${asset.height}` } : undefined}
        />
      </button>

      <div className="pointer-events-none absolute inset-x-0 top-0 flex items-start justify-between p-2">
        <div className="pointer-events-auto" onClick={(e) => e.stopPropagation()}>
          <Checkbox
            checked={selected}
            onCheckedChange={() => onToggle(null)}
            className={cn("size-5 bg-white/90 shadow transition-opacity", selected ? "opacity-100" : "opacity-0 group-hover:opacity-100")}
            aria-label="Select image"
          />
        </div>
        <div className="flex gap-1">
          {isPrimary && (
            <span className="rounded-md bg-amber-400 px-1.5 py-0.5 text-[10px] font-semibold text-amber-950 shadow">PRIMARY</span>
          )}
          {asset.duplicate_of_id && <span className="rounded-md bg-zinc-900/70 px-1.5 py-0.5 text-[10px] font-medium text-white">DUPLICATE</span>}
          {excluded && <span className="rounded-md bg-zinc-900/70 px-1.5 py-0.5 text-[10px] font-medium text-white">EXCLUDED</span>}
        </div>
      </div>

      <div className="flex items-center gap-1 border-t px-2 py-1.5">
        {dragHandle}
        <div className="min-w-0 flex-1 text-[11px] leading-tight">
          <div className="truncate font-medium text-foreground">{asset.custom_name || CATEGORY_LABELS[asset.category]}</div>
          <div className="truncate text-muted-foreground tabular-nums">
            {asset.width}×{asset.height}
            {showProduct ? ` · ${showProduct}` : ""}
          </div>
        </div>
        <Tooltip content="Full screen">
          <Button size="icon-sm" variant="ghost" className="size-7" onClick={onOpen}>
            <Maximize2Icon className="size-3.5" />
          </Button>
        </Tooltip>
        <Tooltip content="Download original">
          <Button size="icon-sm" variant="ghost" className="size-7" asChild>
            <a href={media.download(asset.id)}>
              <DownloadIcon className="size-3.5" />
            </a>
          </Button>
        </Tooltip>
        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <Button size="icon-sm" variant="ghost" className="size-7">
              <MoreHorizontalIcon className="size-3.5" />
            </Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="end" className="w-52">
            {actions.onSetPrimary && (
              <DropdownMenuItem onSelect={() => actions.onSetPrimary!(asset)} disabled={isPrimary}>
                <StarIcon /> Set as primary image
              </DropdownMenuItem>
            )}
            {actions.onRename && (
              <DropdownMenuItem onSelect={onRenameRequest}>
                <PencilIcon /> Rename file
              </DropdownMenuItem>
            )}
            {actions.onSetSelected && (
              <DropdownMenuItem onSelect={() => actions.onSetSelected!([asset.id], !asset.selected)}>
                {asset.selected ? <EyeOffIcon /> : <EyeIcon />} {asset.selected ? "Remove from export" : "Include in export"}
              </DropdownMenuItem>
            )}
            {actions.onMove && (
              <DropdownMenuSub>
                <DropdownMenuSubTrigger>
                  <FolderInputIcon /> Move to category
                </DropdownMenuSubTrigger>
                <DropdownMenuSubContent>
                  {CATEGORY_ORDER.map((c) => (
                    <DropdownMenuItem key={c} onSelect={() => actions.onMove!([asset.id], c)} disabled={c === asset.category}>
                      {c === asset.category && <CheckIcon />} {CATEGORY_LABELS[c]}
                    </DropdownMenuItem>
                  ))}
                </DropdownMenuSubContent>
              </DropdownMenuSub>
            )}
            <DropdownMenuSeparator />
            <DropdownMenuItem onSelect={() => navigator.clipboard.writeText(asset.original_url).then(() => toast.success("Image URL copied"))}>
              <CopyIcon /> Copy image URL
            </DropdownMenuItem>
            <DropdownMenuLabel className="break-all font-mono text-[10px] font-normal">{asset.original_url.split("/").pop()}</DropdownMenuLabel>
          </DropdownMenuContent>
        </DropdownMenu>
      </div>
    </div>
  );
}

function SortableTile(props: TileProps) {
  const { attributes, listeners, setNodeRef, transform, transition, isDragging } = useSortable({ id: props.asset.id, disabled: !props.sortable });
  const style = { transform: CSS.Transform.toString(transform), transition, opacity: isDragging ? 0.35 : 1 };
  return (
    <div ref={setNodeRef} style={style} className={props.layout === "masonry" ? "break-inside-avoid" : ""}>
      <TileInner
        {...props}
        dragHandle={
          props.sortable ? (
            <button {...attributes} {...listeners} className="-ml-1 cursor-grab touch-none rounded p-1 text-zinc-400 hover:bg-accent hover:text-zinc-700 active:cursor-grabbing" aria-label="Drag to reorder">
              <GripVerticalIcon className="size-3.5" />
            </button>
          ) : null
        }
      />
    </div>
  );
}

export function GalleryBoard({
  assets,
  primaryId,
  sortable = false,
  showCategoryBar = false,
  productLabel,
  exportName,
  actions = {},
  emptyText = "No images in this view.",
}: {
  assets: Asset[];
  primaryId?: string | null;
  sortable?: boolean;
  showCategoryBar?: boolean;
  productLabel?: (a: Asset) => string | undefined;
  exportName?: string;
  actions?: GalleryActions;
  emptyText?: string;
}) {
  const [layout, setLayout] = useLayoutPref();
  const [order, setOrder] = useState<string[]>(() => assets.map((a) => a.id));
  const [selection, setSelection] = useState<Set<string>>(new Set());
  const [lastClicked, setLastClicked] = useState<string | null>(null);
  const [filter, setFilter] = useState<Category | null>(null);
  const [lightbox, setLightbox] = useState<number | null>(null);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [renaming, setRenaming] = useState<Asset | null>(null);
  const [renameValue, setRenameValue] = useState("");
  const { run, busy } = useExport();

  const byId = useMemo(() => new Map(assets.map((a) => [a.id, a])), [assets]);
  useEffect(() => {
    if (!activeId) setOrder(assets.map((a) => a.id));
  }, [assets, activeId]);
  useEffect(() => {
    setSelection((s) => new Set([...s].filter((id) => byId.has(id))));
  }, [byId]);

  const ordered = order.map((id) => byId.get(id)).filter(Boolean) as Asset[];
  const visible = filter ? ordered.filter((a) => a.category === filter) : ordered;
  const counts = useMemo(() => {
    const c: Partial<Record<Category, number>> = {};
    for (const a of assets) c[a.category] = (c[a.category] || 0) + 1;
    return c;
  }, [assets]);

  const sensors = useSensors(
    useSensor(PointerSensor, { activationConstraint: { distance: 6 } }),
    useSensor(KeyboardSensor, { coordinateGetter: sortableKeyboardCoordinates }),
  );

  const toggle = (id: string, e: React.MouseEvent | null) => {
    setSelection((prev) => {
      const next = new Set(prev);
      if (e?.shiftKey && lastClicked) {
        const ids = visible.map((a) => a.id);
        const [a, b] = [ids.indexOf(lastClicked), ids.indexOf(id)].sort((x, y) => x - y);
        ids.slice(a, b + 1).forEach((x) => next.add(x));
      } else if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
    setLastClicked(id);
  };

  const onDragStart = (e: DragStartEvent) => setActiveId(String(e.active.id));
  const onDragEnd = (e: DragEndEvent) => {
    const active = String(e.active.id);
    const over = e.over ? String(e.over.id) : null;
    setActiveId(null);
    if (!over) return;
    if (over.startsWith("cat:")) {
      const category = over.slice(4) as Category;
      const ids = selection.has(active) ? [...selection] : [active];
      actions.onMove?.(ids, category);
      toast.success(`Moved ${ids.length} image${ids.length > 1 ? "s" : ""} to ${CATEGORY_LABELS[category]}`);
      return;
    }
    if (active !== over) {
      const next = arrayMove(order, order.indexOf(active), order.indexOf(over));
      setOrder(next);
      actions.onReorder?.(next);
    }
  };

  const selectedIds = [...selection];
  const allVisibleSelected = visible.length > 0 && visible.every((a) => selection.has(a.id));
  const someSelected = selectedIds.length > 0;
  const activeAsset = activeId ? byId.get(activeId) : null;

  const tiles = visible.map((a) => (
    <SortableTile
      key={a.id}
      asset={a}
      layout={layout}
      selected={selection.has(a.id)}
      isPrimary={a.id === primaryId}
      sortable={sortable}
      showProduct={productLabel?.(a)}
      onToggle={(e) => toggle(a.id, e)}
      onOpen={() => setLightbox(visible.indexOf(a))}
      actions={actions}
      onRenameRequest={() => {
        setRenaming(a);
        setRenameValue(a.custom_name ?? "");
      }}
    />
  ));

  return (
    <DndContext sensors={sensors} collisionDetection={closestCenter} onDragStart={onDragStart} onDragEnd={onDragEnd} onDragCancel={() => setActiveId(null)}>
      <div className="sticky top-14 z-20 -mx-1 mb-4 flex flex-wrap items-center gap-2 rounded-xl border bg-white/90 px-3 py-2 shadow-xs backdrop-blur lg:top-2">
        <Checkbox
          checked={allVisibleSelected ? true : someSelected ? "indeterminate" : false}
          onCheckedChange={() => setSelection(allVisibleSelected ? new Set() : new Set(visible.map((a) => a.id)))}
          aria-label="Select all"
        />
        <span className="text-sm text-muted-foreground">
          {someSelected ? `${selectedIds.length} selected` : `${visible.length} image${visible.length === 1 ? "" : "s"}`}
        </span>
        {someSelected && (
          <motion.div initial={{ opacity: 0, x: -4 }} animate={{ opacity: 1, x: 0 }} className="flex flex-wrap items-center gap-1.5">
            <Button
              size="sm"
              variant="brand"
              disabled={busy}
              onClick={() => run({ preset: "custom", asset_ids: selectedIds, info: false, master: false, label: exportName ? `${exportName}_selection` : "Selected_Images" }, "Zipping selected images")}
            >
              <DownloadIcon /> Download ({selectedIds.length})
            </Button>
            {actions.onSetSelected && (
              <>
                <Button size="sm" variant="outline" onClick={() => actions.onSetSelected!(selectedIds, true)}>
                  <EyeIcon /> Include
                </Button>
                <Button size="sm" variant="outline" onClick={() => actions.onSetSelected!(selectedIds, false)}>
                  <EyeOffIcon /> Exclude
                </Button>
              </>
            )}
            {actions.onMove && (
              <DropdownMenu>
                <DropdownMenuTrigger asChild>
                  <Button size="sm" variant="outline">
                    <FolderInputIcon /> Move to
                  </Button>
                </DropdownMenuTrigger>
                <DropdownMenuContent>
                  {CATEGORY_ORDER.map((c) => (
                    <DropdownMenuItem key={c} onSelect={() => (actions.onMove!(selectedIds, c), setSelection(new Set()))}>
                      {CATEGORY_LABELS[c]}
                    </DropdownMenuItem>
                  ))}
                </DropdownMenuContent>
              </DropdownMenu>
            )}
            <Button size="sm" variant="ghost" onClick={() => setSelection(new Set())}>
              Clear
            </Button>
          </motion.div>
        )}
        <div className="ml-auto flex items-center gap-1 rounded-lg bg-muted p-0.5">
          <Tooltip content="Masonry">
            <button onClick={() => setLayout("masonry")} className={cn("rounded-md p-1.5 cursor-pointer", layout === "masonry" && "bg-white shadow-xs")} aria-label="Masonry layout">
              <LayoutPanelTopIcon className="size-4" />
            </button>
          </Tooltip>
          <Tooltip content="Grid">
            <button onClick={() => setLayout("grid")} className={cn("rounded-md p-1.5 cursor-pointer", layout === "grid" && "bg-white shadow-xs")} aria-label="Grid layout">
              <LayoutGridIcon className="size-4" />
            </button>
          </Tooltip>
        </div>
      </div>

      {showCategoryBar && (
        <div className="mb-4 flex flex-wrap items-center gap-2">
          <button
            onClick={() => setFilter(null)}
            className={cn("rounded-lg border px-3 py-1.5 text-xs font-medium cursor-pointer", !filter ? "border-brand bg-brand-soft text-brand" : "bg-white text-muted-foreground")}
          >
            All <span className="opacity-70">{assets.length}</span>
          </button>
          {CATEGORY_ORDER.filter((c) => counts[c] || actions.onMove).map((c) => (
            <CategoryDrop key={c} category={c} count={counts[c] || 0} active={filter === c} onClick={() => setFilter(filter === c ? null : c)} />
          ))}
          {actions.onMove && <span className="text-xs text-muted-foreground">Drag images onto a category to move them</span>}
        </div>
      )}

      {visible.length === 0 ? (
        <div className="rounded-xl border border-dashed bg-white py-16 text-center text-sm text-muted-foreground">{emptyText}</div>
      ) : (
        <SortableContext items={visible.map((a) => a.id)} strategy={rectSortingStrategy}>
          {layout === "masonry" ? (
            <div className="columns-2 gap-4 sm:columns-3 xl:columns-4 2xl:columns-5">{tiles}</div>
          ) : (
            <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-4 2xl:grid-cols-6">{tiles}</div>
          )}
        </SortableContext>
      )}

      <DragOverlay>
        {activeAsset && (
          <div className="relative w-40 rotate-2 overflow-hidden rounded-xl border bg-white shadow-2xl">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src={media.thumb(activeAsset.id)} alt="" className="aspect-square w-full object-contain" />
            {selection.has(activeAsset.id) && selection.size > 1 && (
              <Badge className="absolute right-2 top-2 bg-brand">{selection.size}</Badge>
            )}
          </div>
        )}
      </DragOverlay>

      <Lightbox assets={visible} index={lightbox} onIndex={setLightbox} onClose={() => setLightbox(null)} primaryId={primaryId} onSetPrimary={actions.onSetPrimary} />

      <Dialog open={!!renaming} onOpenChange={(o) => !o && setRenaming(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Rename file</DialogTitle>
            <DialogDescription>Used for individual downloads and inside ZIP exports. Leave empty to use the export naming pattern.</DialogDescription>
          </DialogHeader>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              if (renaming) actions.onRename?.(renaming.id, renameValue.trim() || null);
              setRenaming(null);
            }}
            className="space-y-4"
          >
            <div className="flex items-center gap-2">
              <Input autoFocus value={renameValue} onChange={(e) => setRenameValue(e.target.value)} placeholder="e.g. bottle-front-view" maxLength={180} />
              <span className="text-sm text-muted-foreground">.{renaming?.file_ext}</span>
            </div>
            <DialogFooter>
              <Button type="button" variant="outline" onClick={() => setRenaming(null)}>
                Cancel
              </Button>
              <Button type="submit">Save</Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </DndContext>
  );
}
