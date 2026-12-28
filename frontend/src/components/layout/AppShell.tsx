import { Bell, Search, Sparkles } from "lucide-react";
import type { ReactNode } from "react";
import { Link, useLocation } from "react-router";

import { cn } from "@/lib/utils";

interface AppShellProps {
  children: ReactNode;
}

const NAV_ITEMS = [
  { to: "/", label: "Explorar", icon: Search, matchPrefix: "/perfumes" },
  { to: "/watchlist", label: "Watchlist", icon: Bell, matchPrefix: "/watchlist" },
  { to: "/recommendations", label: "Recomendações", icon: Sparkles, matchPrefix: "/recommendations" },
] as const;

export function AppShell({ children }: AppShellProps) {
  const { pathname } = useLocation();

  return (
    <div className="min-h-dvh bg-background text-foreground">
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:top-3 focus:left-3 focus:z-50 focus:rounded-sm focus:bg-primary focus:px-4 focus:py-2 focus:text-sm focus:font-medium focus:text-primary-foreground"
      >
        Pular para o conteúdo principal
      </a>

      <header className="sticky top-0 z-30 border-b border-border bg-background">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-4 px-4 sm:px-6">
          <Link
            to="/"
            className="flex min-h-14 items-center gap-3 text-foreground"
          >
            <span
              className="inline-block h-3.5 w-3.5 bg-primary"
              aria-hidden="true"
            />
            <span className="text-sm font-bold uppercase tracking-[0.08em]">
              Scent Scrapper
            </span>
          </Link>

          <nav aria-label="Principal" className="max-w-full overflow-x-auto">
            <ul className="flex items-center gap-0.5 sm:gap-1">
              {NAV_ITEMS.map(({ to, label, icon: Icon, matchPrefix }) => {
                const isActive =
                  to === "/"
                    ? pathname === "/" || pathname.startsWith(matchPrefix)
                    : pathname.startsWith(matchPrefix);
                return (
                  <li key={to}>
                    <Link
                      to={to}
                      aria-current={isActive ? "page" : undefined}
                      className={cn(
                        "inline-flex min-h-14 items-center gap-1.5 border-b-2 px-2.5 text-xs font-medium whitespace-nowrap transition-colors sm:px-4 sm:text-sm",
                        isActive
                          ? "border-primary font-semibold text-foreground"
                          : "border-transparent text-muted-foreground hover:text-foreground",
                      )}
                    >
                      <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
                      <span>{label}</span>
                    </Link>
                  </li>
                );
              })}
            </ul>
          </nav>
        </div>
      </header>

      <main id="main-content" tabIndex={-1} className="mx-auto max-w-7xl px-4 py-8 sm:px-6 focus:outline-none">
        {children}
      </main>
    </div>
  );
}
