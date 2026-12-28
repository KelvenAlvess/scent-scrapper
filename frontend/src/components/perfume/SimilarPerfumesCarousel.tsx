import { ChevronLeft, ChevronRight } from "lucide-react";
import { useCallback, useEffect, useId, useRef, useState } from "react";
import { Link } from "react-router";

import type { RecommendedPerfumeRead } from "@/api/helpers";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { StatusBanner } from "@/components/ui/status-banner";
import { formatCurrencyCents, formatPercentDelta } from "@/lib/format";

interface SimilarPerfumesCarouselProps {
  items: RecommendedPerfumeRead[];
  isLoading: boolean;
  errorMessage?: string | null;
}

export function SimilarPerfumesCarousel({
  items,
  isLoading,
  errorMessage,
}: SimilarPerfumesCarouselProps) {
  const headingId = useId();
  const trackRef = useRef<HTMLDivElement>(null);
  const prevBtnRef = useRef<HTMLButtonElement>(null);
  const nextBtnRef = useRef<HTMLButtonElement>(null);
  const rafRef = useRef<number | null>(null);
  const fallbackTimerRef = useRef<number | null>(null);
  const lastSettledIndexRef = useRef(0);
  const hasInteractedRef = useRef(false);

  const [activeIndex, setActiveIndex] = useState(0);
  const [statusMessage, setStatusMessage] = useState("");
  const [atStart, setAtStart] = useState(true);
  const [atEnd, setAtEnd] = useState(false);

  const getNearestSlideIndex = useCallback(() => {
    const track = trackRef.current;
    if (!track) return 0;
    const slides = Array.from(track.children) as HTMLElement[];
    if (slides.length === 0) return 0;

    const scrollLeft = track.scrollLeft;
    let closestIndex = 0;
    let closestDist = Number.POSITIVE_INFINITY;
    slides.forEach((slide, idx) => {
      const dist = Math.abs(slide.offsetLeft - scrollLeft);
      if (dist < closestDist) {
        closestDist = dist;
        closestIndex = idx;
      }
    });
    return closestIndex;
  }, []);

  const syncEdgeState = useCallback(() => {
    const track = trackRef.current;
    if (!track) return;
    const maxScroll = Math.max(0, track.scrollWidth - track.clientWidth);
    const nextAtStart = track.scrollLeft <= 2;
    const nextAtEnd = track.scrollLeft >= maxScroll - 2;
    setAtStart(nextAtStart);
    setAtEnd(nextAtEnd);
  }, []);

  const handleSettle = useCallback(() => {
    const idx = getNearestSlideIndex();
    setActiveIndex(idx);
    syncEdgeState();
    if (hasInteractedRef.current && idx !== lastSettledIndexRef.current && items.length > 0) {
      lastSettledIndexRef.current = idx;
      setStatusMessage(`Perfume similar ${idx + 1} de ${items.length}: ${items[idx]?.name ?? ""}`);
    }
  }, [getNearestSlideIndex, items, syncEdgeState]);

  useEffect(() => {
    setActiveIndex(0);
    lastSettledIndexRef.current = 0;
    hasInteractedRef.current = false;
    setStatusMessage("");
    if (trackRef.current) {
      trackRef.current.scrollLeft = 0;
    }
    syncEdgeState();
  }, [items, syncEdgeState]);

  useEffect(() => {
    const track = trackRef.current;
    if (!track) return;

    const supportsScrollEnd = "onscrollend" in window;

    const onScroll = () => {
      if (rafRef.current === null) {
        rafRef.current = window.requestAnimationFrame(() => {
          rafRef.current = null;
          const idx = getNearestSlideIndex();
          setActiveIndex((prev) => (prev === idx ? prev : idx));
          syncEdgeState();
        });
      }
      if (!supportsScrollEnd) {
        if (fallbackTimerRef.current !== null) {
          window.clearTimeout(fallbackTimerRef.current);
        }
        fallbackTimerRef.current = window.setTimeout(() => {
          fallbackTimerRef.current = null;
          handleSettle();
        }, 140);
      }
    };

    const onScrollEnd = () => {
      handleSettle();
    };

    const onResize = () => syncEdgeState();

    track.addEventListener("scroll", onScroll, { passive: true });
    if (supportsScrollEnd) {
      track.addEventListener("scrollend", onScrollEnd);
    }
    window.addEventListener("resize", onResize);

    return () => {
      track.removeEventListener("scroll", onScroll);
      if (supportsScrollEnd) {
        track.removeEventListener("scrollend", onScrollEnd);
      }
      window.removeEventListener("resize", onResize);
      if (rafRef.current !== null) window.cancelAnimationFrame(rafRef.current);
      if (fallbackTimerRef.current !== null) window.clearTimeout(fallbackTimerRef.current);
    };
  }, [getNearestSlideIndex, handleSettle, syncEdgeState]);

  // Redirect focus to the opposite control when a focused arrow button becomes disabled.
  useEffect(() => {
    if (atStart && document.activeElement === prevBtnRef.current && !atEnd) {
      nextBtnRef.current?.focus();
    } else if (atEnd && document.activeElement === nextBtnRef.current && !atStart) {
      prevBtnRef.current?.focus();
    }
  }, [atStart, atEnd]);

  const scrollToSlide = (targetIndex: number) => {
    const track = trackRef.current;
    if (!track) return;
    const slides = Array.from(track.children) as HTMLElement[];
    const clamped = Math.max(0, Math.min(slides.length - 1, targetIndex));
    const slide = slides[clamped];
    if (!slide) return;
    hasInteractedRef.current = true;
    setActiveIndex(clamped);
    track.scrollTo({ left: slide.offsetLeft });
  };

  const handleStep = (direction: -1 | 1) => {
    const track = trackRef.current;
    if (!track) return;
    const current = getNearestSlideIndex();
    scrollToSlide(current + direction);
  };

  return (
    <section
      aria-roledescription="carousel"
      aria-labelledby={headingId}
      className="space-y-4 border-t border-border pt-8"
    >
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div className="space-y-1">
          <h2 id={headingId} className="text-lg font-bold tracking-tight">
            Perfumes Similares
          </h2>
          <p className="text-sm text-muted-foreground">
            Alternativas olfativas calculadas por similaridade vetorial (pgvector), incluindo
            contratipos mais acessíveis quando disponíveis.
          </p>
        </div>

        {!isLoading && !errorMessage && items.length > 1 ? (
          <div className="flex shrink-0 items-center gap-1.5">
            <Button
              ref={prevBtnRef}
              type="button"
              variant="outline"
              size="icon"
              disabled={atStart}
              aria-label="Perfumes similares anteriores"
              onClick={() => handleStep(-1)}
              className="h-10 w-10 touch-manipulation"
            >
              <ChevronLeft className="h-4 w-4" aria-hidden="true" />
            </Button>
            <Button
              ref={nextBtnRef}
              type="button"
              variant="outline"
              size="icon"
              disabled={atEnd}
              aria-label="Próximos perfumes similares"
              onClick={() => handleStep(1)}
              className="h-10 w-10 touch-manipulation"
            >
              <ChevronRight className="h-4 w-4" aria-hidden="true" />
            </Button>
          </div>
        ) : null}
      </div>

      {isLoading ? (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {Array.from({ length: 3 }).map((_, index) => (
            <div key={index} className="h-48 animate-pulse rounded-sm border border-border bg-secondary" />
          ))}
        </div>
      ) : errorMessage ? (
        <StatusBanner tone="error">{errorMessage}</StatusBanner>
      ) : items.length === 0 ? (
        <p className="rounded-sm border border-border bg-secondary p-4 text-sm text-muted-foreground">
          Nenhum perfume similar encontrado ainda.
        </p>
      ) : (
        <>
          <div
            ref={trackRef}
            tabIndex={0}
            role="group"
            aria-label="Lista de perfumes similares"
            onPointerDown={() => {
              hasInteractedRef.current = true;
            }}
            onKeyDown={() => {
              hasInteractedRef.current = true;
            }}
            className="carousel-track"
          >
            {items.map((item, index) => (
              <article
                key={item.perfume_id}
                role="group"
                aria-roledescription="slide"
                aria-label={`${index + 1} de ${items.length}`}
                className="carousel-slide flex flex-col justify-between rounded-sm border border-border bg-card p-4 transition-colors hover:border-foreground"
              >
                <div className="space-y-2.5">
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <p className="text-[11px] font-semibold uppercase tracking-wide text-muted-foreground">
                        {item.brand_name}
                      </p>
                      <h3 className="text-base font-bold leading-snug">
                        <Link
                          to={`/perfumes/${item.perfume_id}`}
                          className="hover:text-primary hover:underline"
                        >
                          {item.name}
                        </Link>
                      </h3>
                    </div>
                    <Badge variant="outline" className="tabular-nums shrink-0">
                      {Math.round(item.similarity_score * 100)}% similar
                    </Badge>
                  </div>

                  <div className="flex flex-wrap gap-1">
                    {item.is_clone_alternative ? (
                      <Badge variant="default">Contratipo</Badge>
                    ) : null}
                    {item.is_all_time_low ? (
                      <Badge variant="success">Mínima histórica</Badge>
                    ) : null}
                    {item.concentration ? (
                      <Badge variant="secondary">{item.concentration}</Badge>
                    ) : null}
                  </div>

                  {(item.reasons ?? []).length > 0 ? (
                    <ul className="space-y-0.5 text-xs text-muted-foreground">
                      {(item.reasons ?? []).slice(0, 2).map((reason) => (
                        <li key={reason}>• {reason}</li>
                      ))}
                    </ul>
                  ) : null}
                </div>

                <div className="mt-4 flex items-baseline justify-between border-t border-border pt-3">
                  <span className="tabular-nums text-base font-bold text-foreground">
                    {formatCurrencyCents(item.best_price_cash_cents)}
                  </span>
                  {item.delta_vs_avg_90d_pct !== null && item.delta_vs_avg_90d_pct !== undefined ? (
                    <span className="tabular-nums text-xs font-medium text-emerald-700">
                      {formatPercentDelta(item.delta_vs_avg_90d_pct)} vs. 90d
                    </span>
                  ) : null}
                </div>
              </article>
            ))}
          </div>

          <p className="sr-only" role="status" aria-live="polite">
            {statusMessage}
          </p>

          {items.length > 1 ? (
            <nav
              aria-label="Escolher perfume similar"
              className="flex flex-wrap items-center justify-center gap-1 pt-1"
            >
              {items.map((item, index) => {
                const isActive = index === activeIndex;
                return (
                  <button
                    key={item.perfume_id}
                    type="button"
                    aria-current={isActive ? "true" : undefined}
                    aria-label={`Ir para perfume similar ${index + 1}: ${item.brand_name} ${item.name}`}
                    onClick={() => scrollToSlide(index)}
                    className="flex min-h-6 min-w-6 cursor-pointer items-center justify-center rounded-sm touch-manipulation"
                  >
                    <span
                      className={`block h-1.5 rounded-full transition-all ${
                        isActive ? "w-6 bg-primary" : "w-2 bg-border hover:bg-muted-foreground"
                      }`}
                    />
                  </button>
                );
              })}
            </nav>
          ) : null}
        </>
      )}
    </section>
  );
}
