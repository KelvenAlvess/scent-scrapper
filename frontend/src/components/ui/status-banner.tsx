import { AlertCircle, CheckCircle2, Info } from "lucide-react";
import type { ReactNode } from "react";

import { cn } from "@/lib/utils";

interface StatusBannerProps {
  tone: "info" | "success" | "error";
  children: ReactNode;
  className?: string;
}

export function StatusBanner({ tone, children, className }: StatusBannerProps) {
  const isError = tone === "error";
  const Icon = tone === "success" ? CheckCircle2 : isError ? AlertCircle : Info;

  return (
    <div
      role={isError ? "alert" : "status"}
      aria-live={isError ? "assertive" : "polite"}
      className={cn(
        "flex items-start gap-2.5 rounded-sm border px-3.5 py-2.5 text-sm",
        tone === "success" && "border-emerald-300 bg-emerald-50 text-emerald-900",
        tone === "error" && "border-red-300 bg-red-50 text-red-900",
        tone === "info" && "border-border bg-secondary text-foreground",
        className,
      )}
    >
      <Icon className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
      <div className="min-w-0 flex-1">{children}</div>
    </div>
  );
}
