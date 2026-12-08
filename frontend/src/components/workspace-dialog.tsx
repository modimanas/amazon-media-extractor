"use client";
import { useEffect, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { CopyIcon, FolderKeyIcon } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { decodeRecovery, encodeRecovery, readWorkspace, saveWorkspace, type WorkspaceCreds } from "@/lib/workspace";

export function WorkspaceButton() {
  const [creds, setCreds] = useState<WorkspaceCreds | null>(null);
  const [code, setCode] = useState("");
  const qc = useQueryClient();
  useEffect(() => setCreds(readWorkspace()), []);

  const open = () => {
    const c = decodeRecovery(code);
    if (!c) return toast.error("That recovery code is not valid");
    saveWorkspace(c);
    setCreds(c);
    setCode("");
    qc.invalidateQueries();
    toast.success("Workspace opened");
  };

  return (
    <Dialog onOpenChange={(o) => o && setCreds(readWorkspace())}>
      <DialogTrigger asChild>
        <button className="flex items-center gap-2.5 rounded-lg border bg-white px-3 py-2.5 text-left text-xs shadow-xs hover:bg-accent cursor-pointer">
          <FolderKeyIcon className="size-4 text-zinc-500" />
          <div className="min-w-0">
            <div className="font-medium text-foreground">Anonymous workspace</div>
            <div className="truncate text-muted-foreground">Saved in this browser</div>
          </div>
        </button>
      </DialogTrigger>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Your workspace</DialogTitle>
          <DialogDescription>
            No account needed. Your products and galleries are tied to this browser. Keep the recovery code to open the same workspace on
            another device. Account sign-in can be added later without losing data.
          </DialogDescription>
        </DialogHeader>
        {creds && (
          <div className="space-y-2">
            <Label>Recovery code</Label>
            <div className="flex gap-2">
              <Input readOnly value={encodeRecovery(creds)} className="font-mono text-xs" />
              <Button
                variant="outline"
                size="icon"
                onClick={() => navigator.clipboard.writeText(encodeRecovery(creds)).then(() => toast.success("Copied"))}
              >
                <CopyIcon />
              </Button>
            </div>
          </div>
        )}
        <div className="space-y-2">
          <Label>Open another workspace</Label>
          <div className="flex gap-2">
            <Input value={code} onChange={(e) => setCode(e.target.value)} placeholder="Paste a recovery code" className="font-mono text-xs" />
            <Button onClick={open} disabled={!code.trim()}>
              Open
            </Button>
          </div>
        </div>
        <DialogFooter />
      </DialogContent>
    </Dialog>
  );
}
