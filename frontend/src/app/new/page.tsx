"use client";
import { useMutation } from "@tanstack/react-query";
import { AnimatePresence, motion } from "framer-motion";
import { useRouter } from "next/navigation";
import { useMemo, useRef, useState } from "react";
import {
  AlertCircleIcon, ArrowLeftIcon, CheckCircle2Icon, CopyIcon, FileSpreadsheetIcon, LinkIcon, ListIcon, Loader2Icon, PlayIcon,
  RefreshCwIcon, UploadCloudIcon,
} from "lucide-react";
import { toast } from "sonner";
import { PageHeader } from "@/components/common";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Textarea } from "@/components/ui/textarea";
import { api } from "@/lib/api";
import type { ReviewRow } from "@/lib/types";
import { cn } from "@/lib/utils";

type Source = "single" | "multiple" | "csv";

export default function NewExtraction() {
  const router = useRouter();
  const [source, setSource] = useState<Source>("single");
  const [single, setSingle] = useState("");
  const [multi, setMulti] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [dragOver, setDragOver] = useState(false);
  const [rows, setRows] = useState<ReviewRow[] | null>(null);
  const [include, setInclude] = useState<Set<number>>(new Set());
  const [name, setName] = useState("");
  const [reextract, setReextract] = useState(false);
  const fileRef = useRef<HTMLInputElement>(null);

  const review = useMutation({
    mutationFn: async () => {
      if (source === "csv") {
        if (!file) throw new Error("Choose a CSV file first");
        return api.reviewCsv(file);
      }
      const text = source === "single" ? single : multi;
      if (!text.trim()) throw new Error("Paste at least one Amazon product URL");
      return api.reviewText(text);
    },
    onSuccess: (data) => {
      setRows(data.rows);
      setInclude(new Set(data.rows.filter((r) => r.valid && !r.duplicate_of_row).map((r) => r.row)));
      if (data.truncated) toast.warning("Only the first 1000 URLs were imported");
    },
    onError: (e: Error) => toast.error(e.message),
  });

  const start = useMutation({
    mutationFn: () => {
      const urls = rows!.filter((r) => include.has(r.row)).map((r) => r.canonical_url!);
      return api.startBatch(urls, source, name || undefined, reextract);
    },
    onSuccess: (batch) => {
      toast.success("Extraction started");
      router.push(`/extractions/${batch.id}`);
    },
    onError: (e: Error) => toast.error(e.message),
  });

  const summary = useMemo(() => {
    if (!rows) return null;
    return {
      valid: rows.filter((r) => r.valid && !r.duplicate_of_row).length,
      invalid: rows.filter((r) => !r.valid).length,
      dupes: rows.filter((r) => r.duplicate_of_row).length,
      existing: rows.filter((r) => r.existing_product_id && !r.duplicate_of_row).length,
      markets: [...new Set(rows.filter((r) => r.valid).map((r) => r.marketplace))],
    };
  }, [rows]);

  const selectable = rows?.filter((r) => r.valid && !r.duplicate_of_row) ?? [];
  const allChecked = selectable.length > 0 && selectable.every((r) => include.has(r.row));

  return (
    <>
      <PageHeader title="New extraction" description="Add Amazon product links. You can review everything before extraction starts." />
      <AnimatePresence mode="wait">
        {!rows ? (
          <motion.div key="input" initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -8 }}>
            <Card className="max-w-3xl">
              <CardContent className="p-6">
                <Tabs value={source} onValueChange={(v) => setSource(v as Source)}>
                  <TabsList>
                    <TabsTrigger value="single">
                      <LinkIcon /> Single URL
                    </TabsTrigger>
                    <TabsTrigger value="multiple">
                      <ListIcon /> Multiple URLs
                    </TabsTrigger>
                    <TabsTrigger value="csv">
                      <FileSpreadsheetIcon /> CSV upload
                    </TabsTrigger>
                  </TabsList>
                  <TabsContent value="single" className="space-y-2">
                    <Label htmlFor="single">Amazon product URL</Label>
                    <Input
                      id="single"
                      value={single}
                      onChange={(e) => setSingle(e.target.value)}
                      onKeyDown={(e) => e.key === "Enter" && review.mutate()}
                      placeholder="https://www.amazon.in/dp/B0XXXXXXXX"
                      className="h-11"
                      autoFocus
                    />
                  </TabsContent>
                  <TabsContent value="multiple" className="space-y-2">
                    <Label htmlFor="multi">One URL per line</Label>
                    <Textarea
                      id="multi"
                      value={multi}
                      onChange={(e) => setMulti(e.target.value)}
                      rows={10}
                      placeholder={"https://www.amazon.com/dp/B0XXXXXXXX\nhttps://www.amazon.co.uk/dp/B0YYYYYYYY\nhttps://www.amazon.de/dp/B0ZZZZZZZZ"}
                      className="font-mono text-xs"
                    />
                    <p className="text-xs text-muted-foreground">{multi.split("\n").filter((l) => l.trim()).length} lines</p>
                  </TabsContent>
                  <TabsContent value="csv">
                    <div
                      onDragOver={(e) => (e.preventDefault(), setDragOver(true))}
                      onDragLeave={() => setDragOver(false)}
                      onDrop={(e) => {
                        e.preventDefault();
                        setDragOver(false);
                        const f = e.dataTransfer.files?.[0];
                        if (f) setFile(f);
                      }}
                      onClick={() => fileRef.current?.click()}
                      className={cn(
                        "flex cursor-pointer flex-col items-center justify-center rounded-xl border-2 border-dashed px-6 py-12 text-center transition-colors",
                        dragOver ? "border-brand bg-brand-soft" : "hover:bg-accent/50",
                      )}
                    >
                      <UploadCloudIcon className="mb-3 size-8 text-zinc-400" />
                      {file ? (
                        <>
                          <div className="font-medium">{file.name}</div>
                          <div className="text-xs text-muted-foreground">{(file.size / 1024).toFixed(1)} KB · click to change</div>
                        </>
                      ) : (
                        <>
                          <div className="font-medium">Drop a CSV file or click to browse</div>
                          <div className="mt-1 max-w-sm text-xs text-muted-foreground">
                            Use a <code>url</code> column with full product links, or <code>asin</code> + <code>marketplace</code> columns. Max 5 MB, 1000
                            products.
                          </div>
                        </>
                      )}
                      <input ref={fileRef} type="file" accept=".csv,.tsv,.txt,text/csv" hidden onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
                    </div>
                  </TabsContent>
                </Tabs>
                <div className="mt-6 flex items-center justify-between gap-4 border-t pt-5">
                  <p className="text-xs text-muted-foreground">
                    Supports amazon.com, .in, .co.uk, .de, .ae, .ca, .fr, .it, .es, .co.jp, .com.au and more. The marketplace is detected
                    automatically.
                  </p>
                  <Button onClick={() => review.mutate()} disabled={review.isPending} variant="brand">
                    {review.isPending ? <Loader2Icon className="animate-spin" /> : <CheckCircle2Icon />} Review URLs
                  </Button>
                </div>
              </CardContent>
            </Card>
          </motion.div>
        ) : (
          <motion.div key="review" initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }} className="space-y-4">
            <div className="flex flex-wrap items-center gap-2">
              <Button variant="ghost" size="sm" onClick={() => setRows(null)}>
                <ArrowLeftIcon /> Edit input
              </Button>
              <Badge variant="success">{summary!.valid} ready</Badge>
              {summary!.invalid > 0 && <Badge variant="danger">{summary!.invalid} invalid</Badge>}
              {summary!.dupes > 0 && <Badge variant="secondary">{summary!.dupes} duplicates removed</Badge>}
              {summary!.existing > 0 && <Badge variant="info">{summary!.existing} already extracted</Badge>}
              {summary!.markets.map((m) => (
                <Badge key={m} variant="outline">
                  {m}
                </Badge>
              ))}
            </div>
            <Card>
              <div className="max-h-[55vh] overflow-auto">
                <table className="w-full text-sm">
                  <thead className="sticky top-0 bg-zinc-50 text-left text-xs text-muted-foreground">
                    <tr>
                      <th className="w-10 px-4 py-2.5">
                        <Checkbox checked={allChecked} onCheckedChange={() => setInclude(allChecked ? new Set() : new Set(selectable.map((r) => r.row)))} />
                      </th>
                      <th className="px-2 py-2.5 font-medium">#</th>
                      <th className="px-2 py-2.5 font-medium">Marketplace</th>
                      <th className="px-2 py-2.5 font-medium">ASIN</th>
                      <th className="px-2 py-2.5 font-medium">URL</th>
                      <th className="px-4 py-2.5 font-medium">Status</th>
                    </tr>
                  </thead>
                  <tbody>
                    {rows.map((r) => {
                      const can = r.valid && !r.duplicate_of_row;
                      return (
                        <tr key={r.row} className={cn("border-t", !can && "bg-zinc-50/60 text-muted-foreground")}>
                          <td className="px-4 py-2">
                            <Checkbox
                              disabled={!can}
                              checked={include.has(r.row)}
                              onCheckedChange={(v) =>
                                setInclude((s) => {
                                  const n = new Set(s);
                                  if (v) n.add(r.row);
                                  else n.delete(r.row);
                                  return n;
                                })
                              }
                            />
                          </td>
                          <td className="px-2 py-2 tabular-nums text-muted-foreground">{r.row}</td>
                          <td className="px-2 py-2">{r.marketplace ? <Badge variant="outline">{r.marketplace}</Badge> : "–"}</td>
                          <td className="px-2 py-2 font-mono text-xs">{r.asin ?? "–"}</td>
                          <td className="max-w-[380px] truncate px-2 py-2 text-xs" title={r.input}>
                            {r.input}
                          </td>
                          <td className="px-4 py-2 text-xs">
                            {!r.valid ? (
                              <span className="flex items-center gap-1 text-red-600">
                                <AlertCircleIcon className="size-3.5" /> {r.error}
                              </span>
                            ) : r.duplicate_of_row ? (
                              <span className="flex items-center gap-1">
                                <CopyIcon className="size-3.5" /> Duplicate of row {r.duplicate_of_row}
                              </span>
                            ) : r.existing_product_id ? (
                              <span className="flex items-center gap-1 text-indigo-600">
                                <RefreshCwIcon className="size-3.5" /> Already in workspace ({r.existing_status})
                              </span>
                            ) : (
                              <span className="flex items-center gap-1 text-emerald-600">
                                <CheckCircle2Icon className="size-3.5" /> Ready
                              </span>
                            )}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </Card>
            <Card>
              <CardContent className="flex flex-col gap-4 p-5 md:flex-row md:items-end">
                <div className="flex-1 space-y-2">
                  <Label htmlFor="name">Project name (optional)</Label>
                  <Input id="name" value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. Summer catalogue" />
                </div>
                {summary!.existing > 0 && (
                  <label className="flex items-center gap-2 text-sm">
                    <Switch checked={reextract} onCheckedChange={setReextract} /> Re-extract products already in workspace
                  </label>
                )}
                <Button size="lg" variant="brand" disabled={include.size === 0 || start.isPending} onClick={() => start.mutate()}>
                  {start.isPending ? <Loader2Icon className="animate-spin" /> : <PlayIcon />} Start extraction ({include.size})
                </Button>
              </CardContent>
            </Card>
          </motion.div>
        )}
      </AnimatePresence>
    </>
  );
}
