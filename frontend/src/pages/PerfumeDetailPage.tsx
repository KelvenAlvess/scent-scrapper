import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, BookmarkPlus, ExternalLink, Plus, Star } from "lucide-react";
import { useEffect, useId, useMemo, useRef, useState, type FormEvent } from "react";
import { Link, useParams, useSearchParams } from "react-router";

import { apiClient } from "@/api/client";
import { extractApiError, type CollectionStatus } from "@/api/helpers";
import { LinkListingModal } from "@/components/perfume/LinkListingModal";
import { OffersSection } from "@/components/perfume/OffersSection";
import { PriceHistoryChart } from "@/components/perfume/PriceHistoryChart";
import { WatchlistModal } from "@/components/perfume/WatchlistModal";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select } from "@/components/ui/select";
import { StatusBanner } from "@/components/ui/status-banner";
import {
  formatCollectionStatus,
  formatCurrencyCents,
  formatGender,
  formatPackagingType,
  formatPercentDelta,
  formatRelationType,
} from "@/lib/format";
import { useDocumentTitle } from "@/lib/useDocumentTitle";

export function PerfumeDetailPage() {
  const { id } = useParams<{ id: string }>();
  const [searchParams, setSearchParams] = useSearchParams();
  const queryClient = useQueryClient();

  const variantParam = searchParams.get("variant");
  const autoTriggerLive = searchParams.get("live") === "1";

  const [manualLinkOpen, setManualLinkOpen] = useState(false);
  const [watchlistModalOpen, setWatchlistModalOpen] = useState(false);
  const [newVariantOpen, setNewVariantOpen] = useState(false);
  const [collectionModalOpen, setCollectionModalOpen] = useState(false);
  const [feedback, setFeedback] = useState<{
    tone: "success" | "error" | "info";
    message: string;
  } | null>(null);

  const [newVol, setNewVol] = useState("100");
  const [newPkg, setNewPkg] = useState<"regular" | "tester" | "decant" | "refill" | "coffret">(
    "regular",
  );
  const [newEan, setNewEan] = useState("");
  const [newVariantError, setNewVariantError] = useState<string | null>(null);

  const [colStatus, setColStatus] = useState<CollectionStatus>("owned");
  const [colRating, setColRating] = useState<number | null>(5);
  const [colNotes, setColNotes] = useState("");

  const offersSectionRef = useRef<HTMLDivElement>(null);
  const volId = useId();
  const pkgId = useId();
  const eanId = useId();
  const colStatusId = useId();
  const colNotesId = useId();

  const perfumeQuery = useQuery({
    queryKey: ["perfume", id],
    queryFn: async () => {
      const { data, error } = await apiClient.GET("/api/perfumes/{perfume_id}", {
        params: { path: { perfume_id: id ?? "" } },
      });
      if (error || !data) {
        throw new Error(extractApiError(error, "Perfume não encontrado."));
      }
      return data;
    },
    enabled: Boolean(id),
  });

  const storesQuery = useQuery({
    queryKey: ["stores"],
    queryFn: async () => {
      const { data, error } = await apiClient.GET("/api/stores");
      if (error || !data) return [];
      return data;
    },
    staleTime: 5 * 60_000,
  });

  const watchlistQuery = useQuery({
    queryKey: ["watchlist"],
    queryFn: async () => {
      const { data, error } = await apiClient.GET("/api/watchlist");
      if (error || !data) return [];
      return data;
    },
  });

  const collectionQuery = useQuery({
    queryKey: ["collection"],
    queryFn: async () => {
      const { data, error } = await apiClient.GET("/api/collection");
      if (error || !data) return [];
      return data;
    },
  });

  const similarQuery = useQuery({
    queryKey: ["perfume-similar", id],
    queryFn: async () => {
      const { data, error } = await apiClient.GET("/api/perfumes/{perfume_id}/similar", {
        params: {
          path: { perfume_id: id ?? "" },
          query: { limit: 6 },
        },
      });
      if (error || !data) {
        throw new Error(extractApiError(error, "Não foi possível carregar similares."));
      }
      return data;
    },
    enabled: Boolean(id),
  });

  const perfume = perfumeQuery.data;
  useDocumentTitle(perfume ? `${perfume.brand.name} ${perfume.name}` : "Detalhe do Perfume");

  const activeVariant = useMemo(() => {
    const variants = perfume?.variants ?? [];
    if (variants.length === 0) return undefined;
    if (variantParam) {
      const match = variants.find((item) => item.id === variantParam);
      if (match) return match;
    }
    return variants[0];
  }, [perfume, variantParam]);

  const activeWatchlistItem = useMemo(() => {
    if (!activeVariant || !watchlistQuery.data) return undefined;
    return watchlistQuery.data.find((item) => item.variant_id === activeVariant.id);
  }, [activeVariant, watchlistQuery.data]);

  const existingCollectionEntry = useMemo(() => {
    if (!perfume || !collectionQuery.data) return undefined;
    return collectionQuery.data.find((item) => item.perfume_id === perfume.id);
  }, [perfume, collectionQuery.data]);

  useEffect(() => {
    if (!collectionModalOpen) return;
    setColStatus(existingCollectionEntry?.status ?? "owned");
    setColRating(existingCollectionEntry?.rating ?? 5);
    setColNotes(existingCollectionEntry?.personal_notes ?? "");
  }, [collectionModalOpen, existingCollectionEntry]);

  const createVariantMutation = useMutation({
    mutationFn: async () => {
      const volume = Number.parseInt(newVol.trim(), 10);
      if (!Number.isInteger(volume) || volume < 1 || volume > 2000) {
        throw new Error("Informe um volume válido em ml (1 a 2000).");
      }
      const { data, error } = await apiClient.POST("/api/perfumes/{perfume_id}/variants", {
        params: { path: { perfume_id: id ?? "" } },
        body: {
          volume_ml: volume,
          packaging_type: newPkg,
          ean_gtin: newEan.trim() || null,
        },
      });
      if (error || !data) {
        throw new Error(extractApiError(error, "Não foi possível criar a variante."));
      }
      return data;
    },
    onSuccess: (created) => {
      queryClient.invalidateQueries({ queryKey: ["perfume", id] });
      const next = new URLSearchParams(searchParams);
      next.set("variant", created.id);
      setSearchParams(next);
      setNewVariantOpen(false);
      setNewEan("");
      setNewVariantError(null);
      setFeedback({
        tone: "success",
        message: `Variante ${created.volume_ml} ml (${formatPackagingType(created.packaging_type)}) adicionada.`,
      });
    },
    onError: (err) => {
      setNewVariantError((err as Error).message);
    },
  });

  const collectionMutation = useMutation({
    mutationFn: async () => {
      if (!perfume) throw new Error("Perfume não carregado.");
      const { data, error } = await apiClient.PUT("/api/collection", {
        body: {
          perfume_id: perfume.id,
          status: colStatus,
          rating: colStatus === "disliked" ? null : colRating,
          personal_notes: colNotes.trim() || null,
        },
      });
      if (error || !data) {
        throw new Error(extractApiError(error, "Erro ao salvar na coleção."));
      }
      return data;
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["collection"] });
      queryClient.invalidateQueries({ queryKey: ["for-you"] });
      setCollectionModalOpen(false);
      setFeedback({
        tone: "success",
        message: "Coleção pessoal atualizada.",
      });
    },
    onError: (err) => {
      setFeedback({ tone: "error", message: (err as Error).message });
    },
  });

  const handleSelectVariant = (variantId: string) => {
    const next = new URLSearchParams(searchParams);
    next.set("variant", variantId);
    next.delete("live");
    setSearchParams(next);
  };

  const handleNewVariantSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setNewVariantError(null);
    createVariantMutation.mutate();
  };

  const handleCollectionSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    collectionMutation.mutate();
  };

  if (perfumeQuery.isLoading) {
    return (
      <div className="space-y-4">
        <div className="h-8 w-40 animate-pulse bg-secondary" />
        <div className="h-28 animate-pulse bg-secondary" />
        <div className="h-72 animate-pulse bg-secondary" />
      </div>
    );
  }

  if (perfumeQuery.isError || !perfume) {
    return (
      <div className="space-y-4">
        <Link
          to="/"
          className="inline-flex items-center gap-1.5 text-sm font-medium text-muted-foreground hover:text-foreground"
        >
          <ArrowLeft className="h-4 w-4" aria-hidden="true" />
          <span>Voltar para a busca</span>
        </Link>
        <StatusBanner tone="error">
          {perfumeQuery.error
            ? (perfumeQuery.error as Error).message
            : "Perfume não encontrado no catálogo."}
        </StatusBanner>
      </div>
    );
  }

  const topNotes = perfume.notes?.top ?? [];
  const heartNotes = perfume.notes?.heart ?? [];
  const baseNotes = perfume.notes?.base ?? [];
  const accords = perfume.accords ?? [];
  const relations = perfume.relations ?? [];
  const variants = perfume.variants ?? [];
  const hasPyramid = topNotes.length > 0 || heartNotes.length > 0 || baseNotes.length > 0;

  return (
    <div className="space-y-10">
      <div className="space-y-4">
        <nav aria-label="Breadcrumb">
          <Link
            to="/"
            className="inline-flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-muted-foreground hover:text-foreground"
          >
            <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Catálogo</span>
          </Link>
        </nav>

        <header className="flex flex-col gap-4 border-b border-border pb-6 lg:flex-row lg:items-end lg:justify-between">
          <div className="space-y-2">
            <p className="text-xs font-semibold uppercase tracking-[0.06em] text-muted-foreground">
              {perfume.brand.name}
              {perfume.brand.country ? ` · ${perfume.brand.country}` : ""}
              {perfume.release_year ? ` · ${perfume.release_year}` : ""}
            </p>
            <h1 className="text-3xl font-bold tracking-tight sm:text-4xl">{perfume.name}</h1>
            <div className="flex flex-wrap items-center gap-2 pt-1">
              {perfume.concentration ? (
                <Badge variant="outline">{perfume.concentration}</Badge>
              ) : null}
              <Badge variant="secondary">{formatGender(perfume.gender)}</Badge>
              {existingCollectionEntry ? (
                <Badge variant="success">
                  {formatCollectionStatus(existingCollectionEntry.status)}
                  {existingCollectionEntry.rating ? ` · ${existingCollectionEntry.rating}/5` : ""}
                </Badge>
              ) : null}
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => setCollectionModalOpen(true)}
            >
              <BookmarkPlus className="h-4 w-4" aria-hidden="true" />
              <span>{existingCollectionEntry ? "Editar na coleção" : "Adicionar à coleção"}</span>
            </Button>
            {perfume.external_url ? (
              <Button asChild variant="outline" size="sm">
                <a href={perfume.external_url} target="_blank" rel="noopener noreferrer">
                  <span>Referência externa</span>
                  <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" />
                </a>
              </Button>
            ) : null}
          </div>
        </header>

        {feedback ? (
          <StatusBanner tone={feedback.tone}>
            <div className="flex items-center justify-between gap-2">
              <span>{feedback.message}</span>
              <button
                type="button"
                onClick={() => setFeedback(null)}
                className="cursor-pointer text-xs font-semibold underline"
              >
                Dispensar
              </button>
            </div>
          </StatusBanner>
        ) : null}
      </div>

      {/* Olfactory info + Accords + Relations */}
      <section className="grid gap-6 lg:grid-cols-3">
        <div className="space-y-4 lg:col-span-2">
          <h2 className="text-sm font-semibold uppercase tracking-wide text-muted-foreground">
            Pirâmide olfativa
          </h2>
          {hasPyramid ? (
            <div className="grid gap-px border border-border bg-border sm:grid-cols-3">
              {[
                { label: "Notas de topo", notes: topNotes },
                { label: "Notas de coração", notes: heartNotes },
                { label: "Notas de fundo", notes: baseNotes },
              ].map((tier) => (
                <div key={tier.label} className="bg-card p-4">
                  <h3 className="text-[11px] font-semibold uppercase tracking-wide text-muted-foreground">
                    {tier.label}
                  </h3>
                  {tier.notes.length > 0 ? (
                    <ul className="mt-2.5 flex flex-wrap gap-1.5">
                      {tier.notes.map((note) => (
                        <li key={note}>
                          <Link
                            to={`/?note=${encodeURIComponent(note)}`}
                            className="inline-flex rounded-sm border border-border bg-secondary px-2 py-0.5 text-xs font-medium text-foreground transition-colors hover:border-primary hover:text-primary"
                          >
                            {note}
                          </Link>
                        </li>
                      ))}
                    </ul>
                  ) : (
                    <p className="mt-2 text-xs text-muted-foreground">Não informado</p>
                  )}
                </div>
              ))}
            </div>
          ) : (
            <p className="rounded-sm border border-border bg-secondary p-4 text-sm text-muted-foreground">
              Pirâmide olfativa não cadastrada para este perfume.
            </p>
          )}

          {accords.length > 0 ? (
            <div className="space-y-2">
              <h3 className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
                Acordes principais
              </h3>
              <div className="flex flex-wrap gap-1.5">
                {accords.map((accord) => (
                  <Badge key={accord} variant="outline">
                    {accord}
                  </Badge>
                ))}
              </div>
            </div>
          ) : null}
        </div>

        <aside className="space-y-3">
          <h2 className="text-sm font-semibold uppercase tracking-wide text-muted-foreground">
            Contratipos e relações
          </h2>
          {relations.length === 0 ? (
            <p className="rounded-sm border border-border bg-secondary p-4 text-sm text-muted-foreground">
              Nenhuma relação de contratipo ou flanker registrada.
            </p>
          ) : (
            <ul className="divide-y divide-border rounded-sm border border-border bg-card">
              {relations.map((rel) => (
                <li
                  key={`${rel.relation_type}-${rel.direction}-${rel.related_perfume_id}`}
                  className="p-3.5"
                >
                  <p className="text-[11px] font-semibold uppercase tracking-wide text-muted-foreground">
                    {rel.direction === "incoming" && rel.relation_type === "inspired_by"
                      ? "Possui contratipo"
                      : rel.direction === "incoming" && rel.relation_type === "flanker_of"
                        ? "Possui flanker"
                        : formatRelationType(rel.relation_type)}
                  </p>
                  <Link
                    to={`/perfumes/${rel.related_perfume_id}`}
                    className="mt-0.5 block text-sm font-semibold text-foreground hover:text-primary hover:underline"
                  >
                    {rel.related_brand_name} — {rel.related_perfume_name}
                  </Link>
                  {rel.notes ? (
                    <p className="mt-1 text-xs text-muted-foreground">{rel.notes}</p>
                  ) : null}
                </li>
              ))}
            </ul>
          )}
        </aside>
      </section>

      {/* Variant Selector */}
      <section className="space-y-3 border-t border-border pt-6">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-semibold uppercase tracking-wide text-muted-foreground">
            Selecione a variante (volume e apresentação)
          </h2>
          <Button type="button" variant="outline" size="sm" onClick={() => setNewVariantOpen(true)}>
            <Plus className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Nova variante</span>
          </Button>
        </div>

        {variants.length === 0 ? (
          <div className="rounded-sm border border-border bg-secondary p-6 text-sm text-muted-foreground">
            Nenhuma variante cadastrada ainda. Adicione uma variante (ex.: 100 ml regular) para
            buscar ofertas e acompanhar preços.
          </div>
        ) : (
          <div className="flex flex-wrap gap-2">
            {variants.map((variant) => {
              const selected = activeVariant?.id === variant.id;
              return (
                <button
                  key={variant.id}
                  type="button"
                  aria-pressed={selected}
                  onClick={() => handleSelectVariant(variant.id)}
                  className={`flex min-h-14 cursor-pointer flex-col items-start rounded-sm border px-4 py-2 text-left transition-colors ${
                    selected
                      ? "border-foreground border-t-2 border-t-primary bg-card"
                      : "border-border bg-secondary hover:bg-card"
                  }`}
                >
                  <span className="tabular-nums text-sm font-bold text-foreground">
                    {variant.volume_ml} ml · {formatPackagingType(variant.packaging_type)}
                  </span>
                  <span className="tabular-nums text-xs text-muted-foreground">
                    {variant.best_price_cash_cents
                      ? formatCurrencyCents(variant.best_price_cash_cents)
                      : `${(variant.offers ?? []).length} anúncio(s)`}
                  </span>
                </button>
              );
            })}
          </div>
        )}
      </section>

      {/* Price History + Offers */}
      {activeVariant ? (
        <>
          <PriceHistoryChart
            variantId={activeVariant.id}
            watchlistItem={activeWatchlistItem}
            onOpenWatchlist={() => setWatchlistModalOpen(true)}
            onTriggerLiveSearch={() => {
              offersSectionRef.current?.scrollIntoView({ behavior: "smooth" });
              const next = new URLSearchParams(searchParams);
              next.set("live", "1");
              setSearchParams(next);
            }}
            onOpenManualLink={() => setManualLinkOpen(true)}
          />

          <div ref={offersSectionRef} className="border-t border-border pt-8">
            <OffersSection
              perfumeId={perfume.id}
              variant={activeVariant}
              autoTriggerLive={autoTriggerLive}
              stores={storesQuery.data ?? []}
              onOpenManualLink={() => setManualLinkOpen(true)}
              onStatusMessage={(tone, message) => setFeedback({ tone, message })}
            />
          </div>

          <LinkListingModal
            open={manualLinkOpen}
            onClose={() => setManualLinkOpen(false)}
            perfumeId={perfume.id}
            variantId={activeVariant.id}
            stores={storesQuery.data ?? []}
            onLinked={(message) => setFeedback({ tone: "success", message })}
          />

          <WatchlistModal
            open={watchlistModalOpen}
            onClose={() => setWatchlistModalOpen(false)}
            variantId={activeVariant.id}
            variantLabel={`${perfume.brand.name} ${perfume.name} ${activeVariant.volume_ml} ml (${formatPackagingType(activeVariant.packaging_type)})`}
            existingItem={activeWatchlistItem}
            onSaved={(message) => setFeedback({ tone: "success", message })}
          />
        </>
      ) : null}

      {/* Similar Perfumes (pgvector) */}
      <section className="space-y-4 border-t border-border pt-8">
        <div className="space-y-1">
          <h2 className="text-lg font-bold tracking-tight">Perfumes Similares</h2>
          <p className="text-sm text-muted-foreground">
            Alternativas olfativas calculadas por similaridade vetorial (pgvector), incluindo
            contratipos mais acessíveis quando disponíveis.
          </p>
        </div>

        {similarQuery.isLoading ? (
          <div className="grid gap-px bg-border sm:grid-cols-2 lg:grid-cols-3">
            {Array.from({ length: 3 }).map((_, index) => (
              <div key={index} className="h-44 animate-pulse bg-secondary" />
            ))}
          </div>
        ) : similarQuery.isError ? (
          <StatusBanner tone="error">{(similarQuery.error as Error).message}</StatusBanner>
        ) : !similarQuery.data || (similarQuery.data.items ?? []).length === 0 ? (
          <p className="rounded-sm border border-border bg-secondary p-4 text-sm text-muted-foreground">
            Nenhum perfume similar encontrado ainda.
          </p>
        ) : (
          <ul className="grid gap-px border border-border bg-border sm:grid-cols-2 lg:grid-cols-3">
            {(similarQuery.data.items ?? []).map((item) => (
              <li key={item.perfume_id} className="flex flex-col justify-between bg-card p-4">
                <div className="space-y-2">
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
              </li>
            ))}
          </ul>
        )}
      </section>

      {/* New Variant Dialog */}
      <Dialog
        open={newVariantOpen}
        onClose={() => {
          setNewVariantError(null);
          setNewVariantOpen(false);
        }}
        title="Nova variante"
        description={`Cadastrar novo volume ou apresentação para ${perfume.brand.name} ${perfume.name}.`}
      >
        <form onSubmit={handleNewVariantSubmit} className="space-y-4">
          {newVariantError ? <StatusBanner tone="error">{newVariantError}</StatusBanner> : null}

          <div className="grid gap-3 sm:grid-cols-2">
            <div className="space-y-1.5">
              <Label htmlFor={volId}>
                Volume (ml) <span aria-hidden="true">*</span>
              </Label>
              <Input
                id={volId}
                name="volume_ml"
                type="text"
                inputMode="numeric"
                pattern="[0-9]*"
                required
                autoFocus
                value={newVol}
                onChange={(event) => setNewVol(event.target.value)}
              />
            </div>

            <div className="space-y-1.5">
              <Label htmlFor={pkgId}>Apresentação</Label>
              <Select
                id={pkgId}
                name="packaging_type"
                value={newPkg}
                onChange={(event) =>
                  setNewPkg(
                    event.target.value as "regular" | "tester" | "decant" | "refill" | "coffret",
                  )
                }
              >
                <option value="regular">Regular</option>
                <option value="tester">Tester</option>
                <option value="decant">Decant</option>
                <option value="refill">Refil</option>
                <option value="coffret">Coffret</option>
              </Select>
            </div>
          </div>

          <div className="space-y-1.5">
            <Label htmlFor={eanId}>EAN / GTIN (opcional)</Label>
            <Input
              id={eanId}
              name="ean_gtin"
              inputMode="numeric"
              placeholder="Ex.: 3348901486385"
              value={newEan}
              onChange={(event) => setNewEan(event.target.value)}
            />
          </div>

          <div className="flex items-center justify-end gap-2 border-t border-border pt-4">
            <Button type="button" variant="outline" onClick={() => setNewVariantOpen(false)}>
              Cancelar
            </Button>
            <Button type="submit" disabled={createVariantMutation.isPending}>
              {createVariantMutation.isPending ? "Criando..." : "Adicionar variante"}
            </Button>
          </div>
        </form>
      </Dialog>

      {/* Collection Quick Modal */}
      <Dialog
        open={collectionModalOpen}
        onClose={() => setCollectionModalOpen(false)}
        title="Minha coleção"
        description={`Registrar avaliação pessoal para ${perfume.brand.name} ${perfume.name}.`}
      >
        <form onSubmit={handleCollectionSubmit} className="space-y-4">
          <div className="space-y-1.5">
            <Label htmlFor={colStatusId}>Status</Label>
            <Select
              id={colStatusId}
              value={colStatus}
              onChange={(event) => setColStatus(event.target.value as CollectionStatus)}
            >
              <option value="owned">Na coleção</option>
              <option value="tested">Testado</option>
              <option value="wishlist">Lista de desejos</option>
              <option value="disliked">Não gostei</option>
            </Select>
          </div>

          {colStatus !== "disliked" ? (
            <fieldset className="space-y-1.5">
              <legend className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
                Avaliação (1 a 5)
              </legend>
              <div className="flex items-center gap-1.5">
                {[1, 2, 3, 4, 5].map((value) => {
                  const selected = colRating !== null && value <= colRating;
                  return (
                    <button
                      key={value}
                      type="button"
                      aria-label={`Nota ${value} de 5`}
                      aria-pressed={colRating === value}
                      onClick={() => setColRating(value)}
                      className="inline-flex h-10 w-10 cursor-pointer items-center justify-center rounded-sm border border-border bg-card hover:bg-secondary"
                    >
                      <Star
                        className={`h-4 w-4 ${selected ? "fill-primary text-primary" : "text-muted-foreground"}`}
                        aria-hidden="true"
                      />
                    </button>
                  );
                })}
                <button
                  type="button"
                  onClick={() => setColRating(null)}
                  className="ml-2 cursor-pointer text-xs text-muted-foreground hover:text-foreground hover:underline"
                >
                  Sem nota
                </button>
              </div>
            </fieldset>
          ) : null}

          <div className="space-y-1.5">
            <Label htmlFor={colNotesId}>Observações pessoais (opcional)</Label>
            <textarea
              id={colNotesId}
              rows={3}
              value={colNotes}
              onChange={(event) => setColNotes(event.target.value)}
              placeholder="Desempenho, ocasiões, projeção..."
              className="w-full rounded-sm border border-input bg-card px-3 py-2 text-sm text-foreground placeholder:text-muted-foreground"
            />
          </div>

          <div className="flex items-center justify-end gap-2 border-t border-border pt-4">
            <Button type="button" variant="outline" onClick={() => setCollectionModalOpen(false)}>
              Cancelar
            </Button>
            <Button type="submit" disabled={collectionMutation.isPending}>
              {collectionMutation.isPending ? "Salvando..." : "Salvar"}
            </Button>
          </div>
        </form>
      </Dialog>
    </div>
  );
}
