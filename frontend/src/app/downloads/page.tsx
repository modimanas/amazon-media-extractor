"use client";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import {
  CheckCircle2Icon, DownloadIcon, FileJsonIcon, FileSpreadsheetIcon, FileTextIcon, FilmIcon, FolderTreeIcon, ImagesIcon, LayersIcon,
  Loader2Icon, PackageIcon, XCircleIcon,
} from "lucide-react";
import { toast } from "sonner";
import { PageHeader, Thumb } from "@/components/common";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Progress } from "@/components/ui/progress";
import { Switch } from "@/components/ui/switch";
import { api, downloadAuthed, media } from "@/lib/api";
import type { ExportPreset, ExportRequest } from "@/lib/types";
import { useExport } from "@/lib/use-export";
import { cn, formatBytes, timeAgo } from "@/lib/utils";

const PRESETS: { id: ExportPreset; title: string; desc: string; icon: React.ElementType; scope: "one" | "many" | "all" }[] = [
  { id: "product_images", title: "All images from one product", desc: "Gallery, description and A+ images in category folders.", icon: ImagesIcon, scope: "one" },
  { id: "product_videos", title: "All videos from one product", desc: "Saved video files plus links for streams.", icon: FilmIcon, scope: "one" },
  { id: "selected_products_images", title: "Images from selected products", desc: "Pick products below; one folder each.", icon: PackageIcon, scope: "many" },
  { id: "aplus_images", title: "All A+ Content images", desc: "A+ modules and brand story images, every product.", icon: LayersIcon, scope: "all" },
  { id: "descriptions", title: "All product descriptions", desc: "description.txt + product.json per product, master catalog.", icon: FileTextIcon, scope: "all" },
  { id: "full_catalog", title: "Complete Amazon catalog", desc: "Everything, organised product-wise, with CSV/XLSX/JSON.", icon: FolderTreeIcon, scope: "all" },
];

export default function DownloadCenter() {
  const [preset, setPreset] = useState<ExportPreset>("full_catalog");
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [root, setRoot] = useState("Amazon_Catalog");
  const [folderTpl, setFolderTpl] = useState("{title}_{asin}");
  const [fileTpl, setFileTpl] = useState("{asin}_{category}_{n:02}");
  const [selectedOnly, setSelectedOnly] = useState(true);
  const [dupes, setDupes] = useState(false);
  const { run, busy } = useExport();
  const products = useQuery({ queryKey: ["products", "done"], queryFn: () => api.products({ status: "completed" }) });
  const jobs = useQuery({
    queryKey: ["exports"],
    queryFn: api.exports,
    refetchInterval: (q) => (q.state.data?.some((j) => j.status === "queued" || j.status === "running") ? 1500 : false),
  });

  const def = PRESETS.find((p) => p.id === preset)!;
  const ids = [...picked];
  const canRun = def.scope === "all" || (def.scope === "one" ? ids.length === 1 : ids.length > 0);

  const go = () => {
    const body: ExportRequest = {
      preset,
      product_ids: def.scope === "all" ? (ids.length ? ids : undefined) : ids,
      root_folder: root,
      product_folder_template: folderTpl,
      filename_template: fileTpl,
      selected_only: selectedOnly,
      include_duplicates: dupes,
    };
    run(body, def.title);
  };

  const pick = (id: string, v: boolean) =>
    setPicked((s) => {
      if (def.scope === "one") return v ? new Set([id]) : new Set();
      const n = new Set(s);
      if (v) n.add(id);
      else n.delete(id);
      return n;
    });

  return (
    <>
      <PageHeader
        title="Download center"
        description="Build organised ZIP downloads. Exports respect your gallery order, primary image, renamed files and export selection."
        actions={
          <>
            <Button variant="outline" size="sm" onClick={() => downloadAuthed("/catalog/csv", "products.csv").catch((e) => toast.error(e.message))}>
              <FileSpreadsheetIcon /> CSV
            </Button>
            <Button variant="outline" size="sm" onClick={() => downloadAuthed("/catalog/xlsx", "products.xlsx").catch((e) => toast.error(e.message))}>
              <FileSpreadsheetIcon /> XLSX
            </Button>
            <Button variant="outline" size="sm" onClick={() => downloadAuthed("/catalog/json", "products.json").catch((e) => toast.error(e.message))}>
              <FileJsonIcon /> JSON
            </Button>
          </>
        }
      />
      <div className="grid gap-6 xl:grid-cols-[1fr_400px]">
        <div className="space-y-6">
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {PRESETS.map((p) => (
              <button
                key={p.id}
                onClick={() => {
                  setPreset(p.id);
                  if (p.scope === "one" && picked.size > 1) setPicked(new Set([...picked].slice(0, 1)));
                }}
                className={cn(
                  "rounded-xl border bg-white p-4 text-left shadow-xs transition-all cursor-pointer hover:shadow-md",
                  preset === p.id && "border-brand ring-2 ring-brand/20",
                )}
              >
                <div className={cn("mb-3 grid size-9 place-items-center rounded-lg", preset === p.id ? "bg-brand text-white" : "bg-zinc-100 text-zinc-600")}>
                  <p.icon className="size-4" />
                </div>
                <div className="text-sm font-medium">{p.title}</div>
                <div className="mt-1 text-xs text-muted-foreground">{p.desc}</div>
              </button>
            ))}
          </div>

          <Card>
            <CardHeader className="flex-row items-center justify-between">
              <div>
                <CardTitle className="text-base">
                  {def.scope === "one" ? "Choose a product" : def.scope === "many" ? "Choose products" : "Products (optional filter)"}
                </CardTitle>
                <CardDescription>
                  {def.scope === "all" ? "Leave empty to include every completed product." : `${picked.size} selected`}
                </CardDescription>
              </div>
              {def.scope !== "one" && (
                <Button size="sm" variant="ghost" onClick={() => setPicked(picked.size ? new Set() : new Set((products.data ?? []).map((p) => p.id)))}>
                  {picked.size ? "Clear" : "Select all"}
                </Button>
              )}
            </CardHeader>
            <CardContent className="max-h-80 space-y-1 overflow-auto">
              {(products.data ?? []).map((p) => (
                <label key={p.id} className="flex cursor-pointer items-center gap-3 rounded-lg px-2 py-1.5 hover:bg-accent">
                  <Checkbox checked={picked.has(p.id)} onCheckedChange={(v) => pick(p.id, !!v)} />
                  <Thumb assetId={p.primary_asset_id} className="size-9 rounded-md" />
                  <div className="min-w-0 flex-1">
                    <div className="truncate text-sm">{p.title}</div>
                    <div className="text-xs text-muted-foreground">
                      {p.marketplace} · {p.asin} · {p.image_count} images · {p.video_count} videos
                    </div>
                  </div>
                </label>
              ))}
              {!products.data?.length && <p className="py-6 text-center text-sm text-muted-foreground">No completed products yet.</p>}
            </CardContent>
          </Card>
        </div>

        <div className="space-y-6">
          <Card>
            <CardHeader>
              <CardTitle className="text-base">Folder & file naming</CardTitle>
              <CardDescription>
                Tokens: <code>{"{index}"}</code> <code>{"{asin}"}</code> <code>{"{brand}"}</code> <code>{"{title}"}</code> <code>{"{marketplace}"}</code>{" "}
                <code>{"{category}"}</code> <code>{"{n}"}</code> <code>{"{width}"}</code> <code>{"{height}"}</code>. Use <code>{"{n:03}"}</code> for zero padding.
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="space-y-1.5">
                <Label>Root folder</Label>
                <Input value={root} onChange={(e) => setRoot(e.target.value)} />
              </div>
              <div className="space-y-1.5">
                <Label>Product folder</Label>
                <Input value={folderTpl} onChange={(e) => setFolderTpl(e.target.value)} className="font-mono text-xs" />
              </div>
              <div className="space-y-1.5">
                <Label>Image file name</Label>
                <Input value={fileTpl} onChange={(e) => setFileTpl(e.target.value)} className="font-mono text-xs" />
                <p className="text-xs text-muted-foreground">Files you renamed in a gallery keep their custom name.</p>
              </div>
              <label className="flex items-center justify-between gap-3 text-sm">
                Only assets included for export
                <Switch checked={selectedOnly} onCheckedChange={setSelectedOnly} />
              </label>
              <label className="flex items-center justify-between gap-3 text-sm">
                Include detected duplicates
                <Switch checked={dupes} onCheckedChange={setDupes} />
              </label>
              <pre className="overflow-x-auto rounded-lg bg-zinc-50 p-3 text-[11px] leading-5 text-zinc-600">{`${root || "Amazon_Catalog"}/
  ${folderTpl.replace("{title}", "Product_Name").replace("{index:03}", "001").replace("{asin}", "B0XXXXXXXX")}/
    Images/
      Product_Gallery/
        primary.jpg  other gallery images...
      A+_Content/
        Product_Description_Images/
    Product_Description.txt  product.json
    Videos/
  Master_Catalog/  products.csv  products.xlsx  products.json`}</pre>
              <Button className="w-full" size="lg" variant="brand" disabled={!canRun || busy} onClick={go}>
                {busy ? <Loader2Icon className="animate-spin" /> : <DownloadIcon />} Build ZIP
              </Button>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle className="text-base">Recent downloads</CardTitle>
            </CardHeader>
            <CardContent className="space-y-2">
              {(jobs.data ?? []).slice(0, 12).map((j) => (
                <div key={j.id} className="rounded-lg border p-3">
                  <div className="flex items-center gap-2">
                    {j.status === "ready" ? (
                      <CheckCircle2Icon className="size-4 text-emerald-600" />
                    ) : j.status === "failed" ? (
                      <XCircleIcon className="size-4 text-red-600" />
                    ) : (
                      <Loader2Icon className="size-4 animate-spin text-indigo-600" />
                    )}
                    <span className="min-w-0 flex-1 truncate text-sm font-medium">{j.filename}</span>
                    {j.status === "ready" && (
                      <Button size="icon-sm" variant="ghost" asChild>
                        <a href={media.exportFile(j.id)} aria-label="Download">
                          <DownloadIcon />
                        </a>
                      </Button>
                    )}
                  </div>
                  {(j.status === "running" || j.status === "queued") && <Progress value={j.progress * 100} className="mt-2 h-1.5" />}
                  <div className="mt-1 flex gap-2 text-xs text-muted-foreground">
                    <span>{timeAgo(j.created_at)}</span>
                    {j.status === "ready" && (
                      <>
                        <span>· {formatBytes(j.bytes)}</span>
                        <span>· {j.file_count} files</span>
                      </>
                    )}
                    {j.error && <Badge variant="danger">{j.error.slice(0, 60)}</Badge>}
                  </div>
                </div>
              ))}
              {!jobs.data?.length && <p className="text-sm text-muted-foreground">No downloads yet.</p>}
            </CardContent>
          </Card>
        </div>
      </div>
    </>
  );
}
