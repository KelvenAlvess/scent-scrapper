import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ExternalLink, Link2, Plus, RefreshCw, Trash2 } from "lucide-react";
import { useCallback, useEffect, useId, useMemo, useRef, useState } from "react";

import { apiClient } from "@/api/client";
import {
  extractApiError,
  type LiveOfferRead,
  type LiveSearchResponse,
  type PerfumeVariantRead,
  type StoreRead,
} from "@/api/helpers";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { StatusBanner } from "@/components/ui/status-banner";
import {
  formatCurrencyCents,
  formatDateTime,
  formatPackagingType,
} from "@/lib/format";

interface OffersSectionProps {
  perfumeId: string;
  variant: PerfumeVariantRead;
  autoTriggerLive: boolean;
  stores: StoreRead[];
  onOpenManualLink: () => void;
  onStatusMessage: (tone: "success" | "error" | "info", message: string) => void;
}

export function OffersSection({
  perfumeId,
  variant,
  autoTriggerLive,
  stores,
  onOpenManualLink,
  onStatusMessage,
}: OffersSectionProps) {
  const queryClient = useQueryClient();
  const [bypassCache, setBypassCache] = useState(false);
  const [liveResult, setLiveResult] = useState<LiveSearchResponse | null>(null);
  const [liveError, setLiveError] = useState<string | null>(null);
  const autoTriggeredForVariantRef = useRef<string | null>(null);
  const bypassCheckboxId = useId();
  const linkedHeadingId = useId();
  const liveHeadingId = useId();

  const sortedLinkedOffers = useMemo(() => {
    return [...(variant.offers ?? [])].sort((a, b) => {
      const aStock = a.in_stock === false ? 1 : 0;
      const bStock = b.in_stock === false ? 1 : 0;
      if (aStock !== bStock) return aStock - bStock;
      const aPrice = a.latest_price_cash_cents ?? Number.POSITIVE_INFINITY;
      const bPrice = b.latest_price_cash_cents ?? Number.POSITIVE_INFINITY;
      return aPrice - bPrice;
    });
  }, [variant.offers]);

  const sortedLiveOffers = useMemo(() => {
    if (!liveResult) return [];
    return [...(liveResult.offers ?? [])].sort((a, b) => {
      const aStock = a.in_stock === false ? 1 : 0;
      const bStock = b.in_stock === false ? 1 : 0;
      if (aStock !== bStock) return aStock - bStock;
      const aPrice = a.price_cash_cents ?? Number.POSITIVE_INFINITY;
      const bPrice = b.price_cash_cents ?? Number.POSITIVE_INFINITY;
      return aPrice - bPrice;
    });
  }, [liveResult]);

  const liveSearchMutation = useMutation({
    mutationFn: async (ignoreCache: boolean) => {
      const { data, error } = await apiClient.GET("/api/perfumes/{perfume_id}/live-offers", {
        params: {
          path: { perfume_id: perfumeId },
          query: {
            variant_id: variant.id,
            limit_per_store: 5,
            bypass_cache: ignoreCache,
          },
        },
      });
      if (error || !data) {
        throw new Error(extractApiError(error, "Falha ao buscar ofertas ao vivo nas lojas."));
      }
      return data;
    },
    onSuccess: (data) => {
      setLiveResult(data);
      setLiveError(null);
      onStatusMessage(
        "info",
        `Busca ao vivo concluída: ${(data.offers ?? []).length} oferta(s) retornada(s).`,
      );
    },
    onError: (err) => {
      setLiveError((err as Error).message);
    },
  });

  const runLiveSearch = useCallback(
    (ignoreCache: boolean) => {
      setLiveError(null);
      liveSearchMutation.mutate(ignoreCache);
    },
    [liveSearchMutation],
  );

  useEffect(() => {
    setLiveResult(null);
    setLiveError(null);
    if (autoTriggerLive && autoTriggeredForVariantRef.current !== variant.id) {
      autoTriggeredForVariantRef.current = variant.id;
      runLiveSearch(false);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [variant.id, autoTriggerLive]);

  const linkOfferMutation = useMutation({
    mutationFn: async (offer: LiveOfferRead) => {
      const { data, error } = await apiClient.POST("/api/listings", {
        body: {
          variant_id: variant.id,
          url: offer.url,
          store_slug: offer.store_slug,
          raw_title: offer.raw_title,
          price_cash_cents: offer.price_cash_cents ?? null,
          price_installment_cents: offer.price_installment_cents ?? null,
          max_installments: offer.max_installments ?? null,
          in_stock: offer.in_stock,
          external_sku: offer.external_sku ?? null,
          match_confidence: offer.match_confidence,
          is_verified: true,
        },
      });
      if (error || !data) {
        throw new Error(extractApiError(error, "Não foi possível vincular a oferta."));
      }
      return data;
    },
    onSuccess: (linked) => {
      queryClient.invalidateQueries({ queryKey: ["perfume", perfumeId] });
      queryClient.invalidateQueries({ queryKey: ["price-history", variant.id] });
      queryClient.invalidateQueries({ queryKey: ["watchlist"] });
      onStatusMessage("success", `Oferta de ${linked.store_name} vinculada à variante.`);
    },
    onError: (err) => {
      onStatusMessage("error", (err as Error).message);
    },
  });

  const deleteListingMutation = useMutation({
    mutationFn: async (listingId: string) => {
      const { error } = await apiClient.DELETE("/api/listings/{listing_id}", {
        params: { path: { listing_id: listingId } },
      });
      if (error) {
        throw new Error(extractApiError(error, "Não foi possível remover o anúncio."));
      }
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["perfume", perfumeId] });
      queryClient.invalidateQueries({ queryKey: ["price-history", variant.id] });
      queryClient.invalidateQueries({ queryKey: ["watchlist"] });
      onStatusMessage("success", "Vínculo de anúncio removido.");
    },
    onError: (err) => {
      onStatusMessage("error", (err as Error).message);
    },
  });

  const linkedUrls = useMemo(
    () => new Set((variant.offers ?? []).map((item) => item.url)),
    [variant.offers],
  );

  return (
    <section className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div className="space-y-1">
          <h2 className="text-lg font-bold tracking-tight">Ofertas da Variante</h2>
          <p className="text-sm text-muted-foreground">
            Compare ofertas já vinculadas ou consulte preços em tempo real nas{" "}
            {stores.length || 7} lojas suportadas.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          <label
            htmlFor={bypassCheckboxId}
            className="inline-flex cursor-pointer items-center gap-2 text-xs text-muted-foreground"
          >
            <input
              id={bypassCheckboxId}
              type="checkbox"
              checked={bypassCache}
              onChange={(event) => setBypassCache(event.target.checked)}
              className="h-4 w-4 accent-[#ff4f00]"
            />
            <span>Ignorar cache</span>
          </label>

          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={onOpenManualLink}
          >
            <Plus className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Vincular URL manual</span>
          </Button>

          <Button
            type="button"
            size="sm"
            onClick={() => runLiveSearch(bypassCache)}
            disabled={liveSearchMutation.isPending}
          >
            <RefreshCw
              className={`h-3.5 w-3.5 ${liveSearchMutation.isPending ? "animate-spin" : ""}`}
              aria-hidden="true"
            />
            <span>
              {liveSearchMutation.isPending ? "Buscando nas lojas..." : "Buscar ofertas ao vivo"}
            </span>
          </Button>
        </div>
      </div>

      {/* Linked offers table */}
      <div className="space-y-2">
        <h3 id={linkedHeadingId} className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
          Ofertas vinculadas ({sortedLinkedOffers.length})
        </h3>

        {sortedLinkedOffers.length === 0 ? (
          <div className="rounded-sm border border-border bg-secondary p-6 text-sm text-muted-foreground">
            Nenhum anúncio vinculado a esta variante ({variant.volume_ml} ml ·{" "}
            {formatPackagingType(variant.packaging_type)}). Execute a busca ao vivo ou vincule uma
            URL manualmente para começar o rastreamento de preços.
          </div>
        ) : (
          <div
            tabIndex={0}
            role="region"
            aria-labelledby={linkedHeadingId}
            className="table-wrapper"
          >
            <table className="data-table">
              <caption className="sr-only">
                Ofertas vinculadas ordenadas pelo menor preço à vista
              </caption>
              <thead>
                <tr>
                  <th scope="col">Loja</th>
                  <th scope="col">Anúncio</th>
                  <th scope="col">À vista (PIX)</th>
                  <th scope="col">Parcelado</th>
                  <th scope="col">Atualizado em</th>
                  <th scope="col">Ações</th>
                </tr>
              </thead>
              <tbody>
                {sortedLinkedOffers.map((offer) => (
                  <tr key={offer.listing_id}>
                    <th scope="row" className="whitespace-nowrap">
                      {offer.store_name}
                    </th>
                    <td data-label="Anúncio">
                      <div className="space-y-1">
                        <p className="font-medium leading-snug text-foreground">
                          {offer.raw_title}
                        </p>
                        <div className="flex flex-wrap gap-1">
                          {offer.is_verified ? <Badge variant="outline">Verificado</Badge> : null}
                          {offer.in_stock === false ? (
                            <Badge variant="destructive">Esgotado</Badge>
                          ) : offer.in_stock === true ? (
                            <Badge variant="success">Em estoque</Badge>
                          ) : null}
                        </div>
                      </div>
                    </td>
                    <td data-label="À vista" className="tabular-nums whitespace-nowrap font-bold">
                      {formatCurrencyCents(offer.latest_price_cash_cents)}
                    </td>
                    <td data-label="Parcelado" className="tabular-nums whitespace-nowrap text-muted-foreground">
                      {offer.latest_price_installment_cents
                        ? offer.max_installments
                          ? `${formatCurrencyCents(offer.latest_price_installment_cents)} (${offer.max_installments}x)`
                          : formatCurrencyCents(offer.latest_price_installment_cents)
                        : "—"}
                    </td>
                    <td data-label="Atualizado" className="tabular-nums whitespace-nowrap text-xs text-muted-foreground">
                      {formatDateTime(offer.captured_at)}
                    </td>
                    <td data-label="Ações">
                      <div className="flex items-center gap-1.5">
                        <Button asChild variant="outline" size="sm">
                          <a
                            href={offer.url}
                            target="_blank"
                            rel="noopener noreferrer"
                            aria-label={`Abrir oferta em ${offer.store_name}`}
                          >
                            <span>Abrir</span>
                            <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" />
                          </a>
                        </Button>
                        <Button
                          type="button"
                          variant="ghost"
                          size="icon"
                          aria-label={`Remover vínculo de ${offer.store_name}`}
                          disabled={deleteListingMutation.isPending}
                          onClick={() => deleteListingMutation.mutate(offer.listing_id)}
                        >
                          <Trash2 className="h-4 w-4 text-destructive" aria-hidden="true" />
                        </Button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Live offers results */}
      {liveError ? <StatusBanner tone="error">{liveError}</StatusBanner> : null}

      {liveResult ? (
        <div className="space-y-3 border-t border-border pt-6">
          <div className="flex flex-wrap items-baseline justify-between gap-2">
            <h3 id={liveHeadingId} className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
              Ofertas ao vivo para &ldquo;{liveResult.query}&rdquo; ({sortedLiveOffers.length})
            </h3>
            {(liveResult.store_errors ?? []).length > 0 ? (
              <span className="text-xs text-amber-800">
                {(liveResult.store_errors ?? []).length} loja(s) retornaram aviso
              </span>
            ) : null}
          </div>

          {(liveResult.store_errors ?? []).length > 0 ? (
            <StatusBanner tone="info">
              <p className="font-semibold">Algumas lojas não puderam responder nesta consulta:</p>
              <ul className="mt-1 list-disc space-y-0.5 pl-4 text-xs">
                {(liveResult.store_errors ?? []).map((err) => (
                  <li key={`${err.store_slug}-${err.error_type}`}>
                    <span className="font-medium">{err.store_name}:</span> {err.message}
                  </li>
                ))}
              </ul>
            </StatusBanner>
          ) : null}

          {sortedLiveOffers.length === 0 ? (
            <div className="rounded-sm border border-border bg-secondary p-6 text-sm text-muted-foreground">
              Nenhuma oferta exata compatível com este produto/variante foi retornada pelas lojas.
              Você pode vincular uma URL manualmente acima ou explorar alternativas no carrossel de{" "}
              <strong>Perfumes Similares</strong> logo abaixo.
            </div>
          ) : (
            <div
              tabIndex={0}
              role="region"
              aria-labelledby={liveHeadingId}
              className="table-wrapper"
            >
              <table className="data-table">
                <caption className="sr-only">
                  Resultados da busca sob demanda nas lojas suportadas
                </caption>
                <thead>
                  <tr>
                    <th scope="col">Loja</th>
                    <th scope="col">Anúncio detectado</th>
                    <th scope="col">À vista (PIX)</th>
                    <th scope="col">Parcelado</th>
                    <th scope="col">Ações</th>
                  </tr>
                </thead>
                <tbody>
                  {sortedLiveOffers.map((offer, index) => {
                    const alreadyLinked = linkedUrls.has(offer.url);
                    const confidencePct = Math.round(offer.match_confidence * 100);
                    return (
                      <tr key={`${offer.store_slug}-${offer.url}-${index}`}>
                        <th scope="row" className="whitespace-nowrap">
                          {offer.store_name}
                        </th>
                        <td data-label="Anúncio">
                          <div className="space-y-1">
                            <p className="font-medium leading-snug text-foreground">
                              {offer.raw_title}
                            </p>
                            <div className="flex flex-wrap gap-1">
                              <Badge variant="outline" className="tabular-nums">
                                Confiança {confidencePct}%
                              </Badge>
                              {offer.detected_volume_ml ? (
                                <Badge variant="secondary" className="tabular-nums">
                                  {offer.detected_volume_ml} ml
                                </Badge>
                              ) : null}
                              {offer.detected_concentration ? (
                                <Badge variant="secondary">
                                  {offer.detected_concentration}
                                </Badge>
                              ) : null}
                              {offer.from_cache ? (
                                <Badge variant="secondary">Cache</Badge>
                              ) : null}
                              {!offer.in_stock ? (
                                <Badge variant="destructive">Esgotado</Badge>
                              ) : null}
                            </div>
                          </div>
                        </td>
                        <td data-label="À vista" className="tabular-nums whitespace-nowrap font-bold">
                          {formatCurrencyCents(offer.price_cash_cents)}
                        </td>
                        <td data-label="Parcelado" className="tabular-nums whitespace-nowrap text-muted-foreground">
                          {offer.price_installment_cents
                            ? offer.max_installments
                              ? `${formatCurrencyCents(offer.price_installment_cents)} (${offer.max_installments}x)`
                              : formatCurrencyCents(offer.price_installment_cents)
                            : "—"}
                        </td>
                        <td data-label="Ações">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <Button
                              type="button"
                              size="sm"
                              variant={alreadyLinked ? "secondary" : "default"}
                              disabled={alreadyLinked || linkOfferMutation.isPending}
                              onClick={() => linkOfferMutation.mutate(offer)}
                            >
                              <Link2 className="h-3.5 w-3.5" aria-hidden="true" />
                              <span>{alreadyLinked ? "Vinculada" : "Vincular oferta"}</span>
                            </Button>
                            <Button asChild variant="outline" size="sm">
                              <a
                                href={offer.url}
                                target="_blank"
                                rel="noopener noreferrer"
                                aria-label={`Abrir anúncio em ${offer.store_name}`}
                              >
                                <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" />
                              </a>
                            </Button>
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </div>
      ) : null}
    </section>
  );
}
