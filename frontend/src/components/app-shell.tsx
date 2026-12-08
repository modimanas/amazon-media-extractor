"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useState } from "react";
import {
  DownloadIcon, FilmIcon, HistoryIcon, ImagesIcon, LayoutDashboardIcon, MenuIcon, PackageIcon, PlusIcon, SparklesIcon, XIcon,
} from "lucide-react";
import { cn } from "@/lib/utils";
import { WorkspaceButton } from "@/components/workspace-dialog";

const NAV = [
  { href: "/", label: "Dashboard", icon: LayoutDashboardIcon },
  { href: "/new", label: "New Extraction", icon: PlusIcon },
  { href: "/products", label: "My Products", icon: PackageIcon },
  { href: "/gallery", label: "Image Gallery", icon: ImagesIcon },
  { href: "/videos", label: "Video Library", icon: FilmIcon },
  { href: "/downloads", label: "Download Center", icon: DownloadIcon },
  { href: "/history", label: "Extraction History", icon: HistoryIcon },
];

function NavLinks({ onNavigate }: { onNavigate?: () => void }) {
  const path = usePathname();
  return (
    <nav className="flex flex-col gap-0.5">
      {NAV.map(({ href, label, icon: Icon }) => {
        const active = href === "/" ? path === "/" : path.startsWith(href) || (href === "/history" && path.startsWith("/extractions"));
        return (
          <Link
            key={href}
            href={href}
            onClick={onNavigate}
            className={cn(
              "group flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition-colors",
              active ? "bg-white text-foreground shadow-xs ring-1 ring-border" : "text-muted-foreground hover:bg-white/70 hover:text-foreground",
            )}
          >
            <Icon className={cn("size-4", active ? "text-brand" : "text-zinc-400 group-hover:text-zinc-600")} />
            {label}
          </Link>
        );
      })}
    </nav>
  );
}

function Brand() {
  return (
    <Link href="/" className="flex items-center gap-2.5 px-2">
      <div className="grid size-8 place-items-center rounded-lg bg-gradient-to-br from-indigo-500 to-violet-600 text-white shadow-sm">
        <SparklesIcon className="size-4" />
      </div>
      <div className="leading-tight">
        <div className="text-sm font-semibold">Media Extractor</div>
        <div className="text-[11px] text-muted-foreground">Amazon product assets</div>
      </div>
    </Link>
  );
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="min-h-screen">
      <aside className="fixed inset-y-0 left-0 z-30 hidden w-60 flex-col border-r bg-sidebar p-3 lg:flex">
        <div className="py-2">
          <Brand />
        </div>
        <div className="mt-6 flex-1">
          <NavLinks />
        </div>
        <WorkspaceButton />
      </aside>

      <header className="sticky top-0 z-30 flex h-14 items-center justify-between border-b bg-background/80 px-4 backdrop-blur lg:hidden">
        <Brand />
        <button onClick={() => setOpen(true)} className="rounded-md p-2 hover:bg-accent" aria-label="Open menu">
          <MenuIcon className="size-5" />
        </button>
      </header>
      {open && (
        <div className="fixed inset-0 z-50 lg:hidden">
          <div className="absolute inset-0 bg-black/30" onClick={() => setOpen(false)} />
          <div className="absolute inset-y-0 left-0 flex w-64 flex-col bg-sidebar p-3 shadow-xl">
            <div className="flex items-center justify-between py-2">
              <Brand />
              <button onClick={() => setOpen(false)} className="rounded-md p-2 hover:bg-accent" aria-label="Close menu">
                <XIcon className="size-4" />
              </button>
            </div>
            <div className="mt-6 flex-1">
              <NavLinks onNavigate={() => setOpen(false)} />
            </div>
            <WorkspaceButton />
          </div>
        </div>
      )}

      <main className="lg:pl-60">
        <div className="mx-auto max-w-[1400px] px-4 py-6 sm:px-6 lg:px-10 lg:py-8">{children}</div>
      </main>
    </div>
  );
}
