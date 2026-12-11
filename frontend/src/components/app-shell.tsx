"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useRef, useState } from "react";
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
    <Link href="/" className="flex min-w-0 items-center gap-2.5 px-2">
      <div className="grid size-8 shrink-0 place-items-center rounded-lg bg-gradient-to-br from-indigo-500 to-violet-600 text-white shadow-sm">
        <SparklesIcon className="size-4" />
      </div>
      <div className="min-w-0 leading-tight">
        <div className="whitespace-nowrap text-sm font-semibold">Media Extractor</div>
        <div className="truncate text-[11px] text-muted-foreground">Amazon product assets</div>
      </div>
    </Link>
  );
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const [open, setOpen] = useState(false);
  const [sidebarOpen, setSidebarOpen] = useState(true);
  const sidebarToggleRef = useRef<HTMLButtonElement>(null);
  const sidebarCloseRef = useRef<HTMLButtonElement>(null);
  const hasMounted = useRef(false);

  useEffect(() => {
    if (!hasMounted.current) {
      hasMounted.current = true;
      return;
    }
    (sidebarOpen ? sidebarCloseRef : sidebarToggleRef).current?.focus();
  }, [sidebarOpen]);

  return (
    <div className="min-h-screen">
      <aside
        aria-hidden={!sidebarOpen}
        inert={!sidebarOpen}
        className={cn(
          "fixed inset-y-0 left-0 z-30 hidden w-60 flex-col border-r bg-sidebar p-3 transition-transform duration-300 ease-in-out motion-reduce:transition-none lg:flex",
          !sidebarOpen && "pointer-events-none -translate-x-full",
        )}
      >
        <div className="relative py-2 pr-8">
          <Brand />
          <button
            onClick={() => setSidebarOpen(false)}
            ref={sidebarCloseRef}
            className="absolute right-0 top-2 rounded-md p-2 text-muted-foreground transition-colors hover:bg-accent hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
            aria-label="Close sidebar"
            title="Close sidebar"
          >
            <XIcon className="size-4" />
          </button>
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

      <main className={cn("transition-[padding] duration-300 ease-in-out motion-reduce:transition-none", sidebarOpen ? "lg:pl-60" : "lg:pl-0")}>
        <div className="mx-auto max-w-[1400px] px-4 py-6 sm:px-6 lg:px-10 lg:py-8">
          {!sidebarOpen && (
            <button
              onClick={() => setSidebarOpen(true)}
              ref={sidebarToggleRef}
              className="fixed left-3 top-3 z-40 hidden size-9 items-center justify-center rounded-md border bg-background text-muted-foreground shadow-sm transition-colors hover:bg-accent hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring lg:inline-flex"
              aria-label="Open sidebar"
              title="Open sidebar"
            >
              <MenuIcon className="size-4" />
            </button>
          )}
          {children}
        </div>
      </main>
    </div>
  );
}
