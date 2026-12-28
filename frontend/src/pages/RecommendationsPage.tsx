import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { BookmarkPlus, Plus, Search, Star, Trash2, TrendingDown } from "lucide-react";
import { useEffect, useId, useMemo, useState, type FormEvent } from "react";
import { Link } from "react-router";

import { apiClient } from "@/api/client";
import {
  extractApiError,
  type CollectionStatus,
  type NotePreferenceType,
  type PerfumeSummaryRead,
  type RecommendedPerfumeRead,
  type UserPerfumeRead,
} from "@/api/helpers";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select } from "@/components/ui/select";
import { StatusBanner } from "@/components/ui/status-banner";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import {
  formatCollectionStatus,
  formatCurrencyCents,
  formatPercentDelta,
  parseReaisToCents,
} from "@/lib/format";
import { useDocumentTitle } from "@/lib/useDocumentTitle";

function RecommendationCard({
  item,
  inCollection,
  onQuickSave,
  saving,
}: {
  item: RecommendedPerfumeRead;
  inCollection: UserPerfumeRead | undefined;
  onQuickSave: (perfumeId: string, status: CollectionStatus) => void;
  saving: boolean;
}) {
  const affinityPct = Math.round(item.similarity_score * 100);
  const reasons = item.reasons ?? [];

  return (
    <li className="flex flex-col justify-between bg-card p-5">
      <div className="space-y-3">
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0">
            <p className="text-[11px] font-semibold uppercase tracking-wide text-muted-foreground">
              {item.brand_name}
              {item.concentration ? ` · ${item.concentration}` : ""}
            </p>
            <h3 className="mt-0.5 text-lg font-bold leading-snug">
              <Link
                to={`/perfumes/${item.perfume_id}`}
                className="hover:text-primary hover:underline"
              >
                {item.name}
              </Link>
            </h3>
          </div>
          <Badge variant="outline" className="tabular-nums shrink-0">
            {affinityPct}% afinidade
          </Badge>
        </div>

        <div className="flex flex-wrap gap-1.5">
          {item.is_all_time_low ? (
            <Badge variant="success">
              <TrendingDown className="h-3 w-3" aria-hidden="true" />
              Mínima histórica
            </Badge>
          ) : null}
          {item.is_clone_alternative ? <Badge variant="default">Contratipo</Badge> : null}
          {inCollection ? (
            <Badge variant="secondary">{formatCollectionStatus(inCollection.status)}</Badge>
          ) : null}
        </div>

        {reasons.length > 0 ? (
          <ul className="space-y-1 border-l-2 border-l-primary pl-3 text-xs text-muted-foreground">
            {reasons.map((reason) => (
              <li key={reason}>{reason}</li>
            ))}
          </ul>
        ) : null}
      </div>

      <div className="mt-5 flex items-end justify-between gap-3 border-t border-border pt-4">
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-wide text-muted-foreground">
            Melhor preço
          </p>
          <p className="tabular-nums text-xl font-bold">
            {item.best_price_cash_cents
              ? formatCurrencyCents(item.best_price_cash_cents)
              : "Sem oferta"}
          </p>
          {item.delta_vs_avg_90d_pct !== null && item.delta_vs_avg_90d_pct !== undefined ? (
            <p
              className={`tabular-nums text-xs font-medium ${
                item.delta_vs_avg_90d_pct < 0 ? "text-emerald-700" : "text-muted-foreground"
              }`}
            >
              {formatPercentDelta(item.delta_vs_avg_90d_pct)} vs. 90d
            </p>
          ) : null}
        </div>

        <Button
          type="button"
          variant={inCollection ? "secondary" : "outline"}
          size="sm"
          disabled={saving || Boolean(inCollection)}
          onClick={() => onQuickSave(item.perfume_id, "wishlist")}
        >
          <BookmarkPlus className="h-3.5 w-3.5" aria-hidden="true" />
          <span>{inCollection ? "Na coleção" : "Salvar desejo"}</span>
        </Button>
      </div>
    </li>
  );
}

export function RecommendationsPage() {
  useDocumentTitle("Coleção & Recomendações");
  const queryClient = useQueryClient();

  const [activeTab, setActiveTab] = useState("for-you");
  const [feedback, setFeedback] = useState<{
    tone: "success" | "error" | "info";
    message: string;
  } | null>(null);

  // Semantic search state
  const [semanticQuery, setSemanticQuery] = useState("");
  const [semanticMaxPrice, setSemanticMaxPrice] = useState("");
  const [semanticInStock, setSemanticInStock] = useState(false);
  const [submittedSemantic, setSubmittedSemantic] = useState<{
    q: string;
    max_price_cents?: number;
    in_stock_only: boolean;
  } | null>(null);

  // For-you filters
  const [forYouMaxPrice, setForYouMaxPrice] = useState("");
  const [appliedForYouMaxPrice, setAppliedForYouMaxPrice] = useState<number | undefined>(undefined);
  const [excludeAvoided, setExcludeAvoided] = useState(false);

  // Collection form state
  const [pickerSearch, setPickerSearch] = useState("");
  const [debouncedPicker, setDebouncedPicker] = useState("");
  const [selectedPerfume, setSelectedPerfume] = useState<PerfumeSummaryRead | null>(null);
  const [colStatus, setColStatus] = useState<CollectionStatus>("owned");
  const [colRating, setColRating] = useState<number | null>(5);
  const [colNotes, setColNotes] = useState("");

  // Note preferences form state
  const [noteName, setNoteName] = useState("");
  const [notePrefType, setNotePrefType] = useState<NotePreferenceType>("preferred");
  const [noteWeight, setNoteWeight] = useState("1.0");

  const semInputId = useId();
  const semPriceId = useId();
  const semStockId = useId();
  const fyPriceId = useId();
  const fyAvoidId = useId();
  const pickerId = useId();
  const colStatusId = useId();
  const colNotesId = useId();
  const noteNameId = useId();
  const noteTypeId = useId();
  const noteWeightId = useId();

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setDebouncedPicker(pickerSearch.trim());
    }, 250);
    return () => window.clearTimeout(timer);
  }, [pickerSearch]);

  const collectionQuery = useQuery({
    queryKey: ["collection"],
    queryFn: async () => {
      const { data, error } = await apiClient.GET("/api/collection");
      if (error || !data) {
        throw new Error(extractApiError(error, "Não foi possível carregar sua coleção."));
      }
      return data;
    },
  });

  const notePrefsQuery = useQuery({
    queryKey: ["note-preferences"],
    queryFn: async () => {
      const { data, error } = await apiClient.GET("/api/preferences/notes");
      if (error || !data) {
        throw new Error(extractApiError(error, "Não foi possível carregar preferências de notas."));
      }
      return data;
    },
  });

  const forYouQuery = useQuery({
    queryKey: ["for-you", appliedForYouMaxPrice, excludeAvoided],
    queryFn: async () => {
      const { data, error } = await apiClient.GET("/api/recommendations/for-you", {
        params: {
          query: {
            limit: 12,
            max_price_cents: appliedForYouMaxPrice,
            exclude_avoided: excludeAvoided,
          },
        },
      });
      if (error || !data) {
        throw new Error(extractApiError(error, "Não foi possível gerar recomendações."));
      }
      return data;
    },
  });

  const semanticSearchQuery = useQuery({
    queryKey: ["semantic-search", submittedSemantic],
    queryFn: async () => {
      if (!submittedSemantic) return null;
      const { data, error } = await apiClient.GET("/api/recommendations/semantic", {
        params: {
          query: {
            q: submittedSemantic.q,
            limit: 9,
            max_price_cents: submittedSemantic.max_price_cents,
            in_stock_only: submittedSemantic.in_stock_only,
          },
        },
      });
      if (error || !data) {
        throw new Error(extractApiError(error, "Erro ao executar busca semântica."));
      }
      return data;
    },
    enabled: Boolean(submittedSemantic),
  });

  const pickerQuery = useQuery({
    queryKey: ["collection-picker", debouncedPicker],
    queryFn: async () => {
      const { data, error } = await apiClient.GET("/api/perfumes/search", {
        params: {
          query: { q: debouncedPicker, limit: 6 },
        },
      });
      if (error || !data) return [];
      return data.items;
    },
    enabled: debouncedPicker.length >= 2 && !selectedPerfume,
  });

  const upsertCollectionMutation = useMutation({
    mutationFn: async (body: {
      perfume_id: string;
      status: CollectionStatus;
      rating?: number | null;
      personal_notes?: string | null;
    }) => {
      const { data, error } = await apiClient.PUT("/api/collection", { body });
      if (error || !data) {
        throw new Error(extractApiError(error, "Não foi possível salvar na coleção."));
      }
      return data;
    },
    onSuccess: (saved) => {
      queryClient.invalidateQueries({ queryKey: ["collection"] });
      queryClient.invalidateQueries({ queryKey: ["for-you"] });
      setSelectedPerfume(null);
      setPickerSearch("");
      setColNotes("");
      setColRating(5);
      setFeedback({
        tone: "success",
        message: `${saved.perfume_name} salvo em "${formatCollectionStatus(saved.status)}".`,
      });
    },
    onError: (err) => {
      setFeedback({ tone: "error", message: (err as Error).message });
    },
  });

  const deleteCollectionMutation = useMutation({
    mutationFn: async (perfumeId: string) => {
      const { error } = await apiClient.DELETE("/api/collection/{perfume_id}", {
        params: { path: { perfume_id: perfumeId } },
      });
      if (error) {
        throw new Error(extractApiError(error, "Não foi possível remover da coleção."));
      }
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["collection"] });
      queryClient.invalidateQueries({ queryKey: ["for-you"] });
      setFeedback({ tone: "success", message: "Perfume removido da coleção." });
    },
    onError: (err) => {
      setFeedback({ tone: "error", message: (err as Error).message });
    },
  });

  const upsertNoteMutation = useMutation({
    mutationFn: async () => {
      const trimmed = noteName.trim();
      if (trimmed.length < 2) {
        throw new Error("Informe uma nota com pelo menos 2 caracteres.");
      }
      const weight = Number(noteWeight.replace(",", "."));
      if (!Number.isFinite(weight) || weight <= 0 || weight > 5) {
        throw new Error("O peso deve estar entre 0,1 e 5,0.");
      }
      const { data, error } = await apiClient.PUT("/api/preferences/notes", {
        body: {
          note_name: trimmed,
          preference: notePrefType,
          weight,
        },
      });
      if (error || !data) {
        throw new Error(extractApiError(error, "Não foi possível salvar a nota."));
      }
      return data;
    },
    onSuccess: (saved) => {
      queryClient.invalidateQueries({ queryKey: ["note-preferences"] });
      queryClient.invalidateQueries({ queryKey: ["for-you"] });
      setNoteName("");
      setNoteWeight("1.0");
      setFeedback({
        tone: "success",
        message: `Nota "${saved.note_name}" salva como ${
          saved.preference === "preferred" ? "preferida" : "evitada"
        }.`,
      });
    },
    onError: (err) => {
      setFeedback({ tone: "error", message: (err as Error).message });
    },
  });

  const deleteNoteMutation = useMutation({
    mutationFn: async (preferenceId: string) => {
      const { error } = await apiClient.DELETE("/api/preferences/notes/{preference_id}", {
        params: { path: { preference_id: preferenceId } },
      });
      if (error) {
        throw new Error(extractApiError(error, "Não foi possível remover a preferência de nota."));
      }
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["note-preferences"] });
      queryClient.invalidateQueries({ queryKey: ["for-you"] });
      setFeedback({ tone: "success", message: "Preferência de nota removida." });
    },
    onError: (err) => {
      setFeedback({ tone: "error", message: (err as Error).message });
    },
  });

  const collectionItems = useMemo(() => collectionQuery.data ?? [], [collectionQuery.data]);
  const collectionByPerfumeId = useMemo(
    () => new Map(collectionItems.map((entry) => [entry.perfume_id, entry])),
    [collectionItems],
  );
  const notePrefs = notePrefsQuery.data ?? [];
  const preferredNotes = notePrefs.filter((n) => n.preference === "preferred");
  const avoidedNotes = notePrefs.filter((n) => n.preference === "avoided");

  const handleSemanticSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const trimmed = semanticQuery.trim();
    if (trimmed.length < 2) {
      setFeedback({
        tone: "error",
        message: "Descreva o perfil desejado com pelo menos 2 caracteres.",
      });
      return;
    }
    const maxCents = semanticMaxPrice.trim() ? parseReaisToCents(semanticMaxPrice) : null;
    if (semanticMaxPrice.trim() && maxCents === null) {
      setFeedback({
        tone: "error",
        message: "Preço máximo inválido. Use o formato 350,00.",
      });
      return;
    }
    setFeedback(null);
    setSubmittedSemantic({
      q: trimmed,
      max_price_cents: maxCents ?? undefined,
      in_stock_only: semanticInStock,
    });
  };

  const handleForYouPriceFilter = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!forYouMaxPrice.trim()) {
      setAppliedForYouMaxPrice(undefined);
      return;
    }
    const maxCents = parseReaisToCents(forYouMaxPrice);
    if (maxCents === null) {
      setFeedback({
        tone: "error",
        message: "Preço máximo inválido. Use o formato 300,00.",
      });
      return;
    }
    setFeedback(null);
    setAppliedForYouMaxPrice(maxCents);
  };

  const handleAddCollectionSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!selectedPerfume) {
      setFeedback({
        tone: "error",
        message: "Pesquise e selecione um perfume da lista antes de salvar.",
      });
      return;
    }
    upsertCollectionMutation.mutate({
      perfume_id: selectedPerfume.id,
      status: colStatus,
      rating: colStatus === "disliked" ? null : colRating,
      personal_notes: colNotes.trim() || null,
    });
  };

  const handleAddNoteSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    upsertNoteMutation.mutate();
  };

  const forYouData = forYouQuery.data;

  return (
    <div className="space-y-8">
      <section className="space-y-1 border-b border-border pb-6">
        <h1 className="text-3xl font-bold tracking-tight">Coleção &amp; Recomendações</h1>
        <p className="max-w-3xl text-sm text-muted-foreground">
          Avalie os perfumes que você já conhece, configure notas preferidas ou evitadas, faça busca
          semântica em linguagem natural e veja sugestões ranqueadas por afinidade olfativa e
          oportunidade de preço.
        </p>
      </section>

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

      <Tabs value={activeTab} onValueChange={setActiveTab}>
        <TabsList>
          <TabsTrigger value="for-you">Para Você</TabsTrigger>
          <TabsTrigger value="collection">
            Minha Coleção ({collectionItems.length})
          </TabsTrigger>
          <TabsTrigger value="notes">Notas Olfativas ({notePrefs.length})</TabsTrigger>
        </TabsList>

        {/* Tab 1: Semantic search + For You feed */}
        <TabsContent value="for-you" className="space-y-10">
          <section className="space-y-4">
            <div className="space-y-1">
              <h2 className="text-lg font-bold tracking-tight">
                Busca semântica em linguagem natural
              </h2>
              <p className="text-sm text-muted-foreground">
                Descreva o clima, ocasião ou acorde desejado — o backend compara via pgvector com a
                pirâmide olfativa dos perfumes.
              </p>
            </div>

            <search>
              <form
                onSubmit={handleSemanticSubmit}
                aria-label="Busca semântica"
                className="space-y-3 rounded-sm border border-border bg-secondary p-4 sm:p-5"
              >
                <div className="grid gap-3 sm:grid-cols-12 sm:items-end">
                  <div className="space-y-1.5 sm:col-span-7">
                    <Label htmlFor={semInputId}>Descrição olfativa</Label>
                    <Input
                      id={semInputId}
                      name="semantic_q"
                      type="search"
                      minLength={2}
                      placeholder="Ex.: amadeirado fresco para calor, baunilha escura para noite..."
                      value={semanticQuery}
                      onChange={(event) => setSemanticQuery(event.target.value)}
                      onKeyDown={(event) => {
                        if (event.nativeEvent.isComposing) return;
                      }}
                    />
                  </div>
                  <div className="space-y-1.5 sm:col-span-3">
                    <Label htmlFor={semPriceId}>Preço máx. (R$)</Label>
                    <Input
                      id={semPriceId}
                      name="semantic_max_price"
                      type="text"
                      inputMode="decimal"
                      placeholder="Opcional"
                      value={semanticMaxPrice}
                      onChange={(event) => setSemanticMaxPrice(event.target.value)}
                    />
                  </div>
                  <div className="sm:col-span-2">
                    <Button type="submit" className="w-full" disabled={semanticSearchQuery.isFetching}>
                      <Search className="h-4 w-4" aria-hidden="true" />
                      <span>Buscar</span>
                    </Button>
                  </div>
                </div>

                <label
                  htmlFor={semStockId}
                  className="inline-flex cursor-pointer items-center gap-2 text-xs text-muted-foreground"
                >
                  <input
                    id={semStockId}
                    type="checkbox"
                    checked={semanticInStock}
                    onChange={(event) => setSemanticInStock(event.target.checked)}
                    className="h-4 w-4 accent-[#ff4f00]"
                  />
                  <span>Mostrar apenas perfumes com oferta em estoque</span>
                </label>
              </form>
            </search>

            {semanticSearchQuery.isError ? (
              <StatusBanner tone="error">
                {(semanticSearchQuery.error as Error).message}
              </StatusBanner>
            ) : null}

            {submittedSemantic ? (
              <div className="space-y-3">
                <div className="flex items-center justify-between gap-2">
                  <p className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
                    Resultados semânticos para &ldquo;{submittedSemantic.q}&rdquo;
                  </p>
                  <button
                    type="button"
                    onClick={() => setSubmittedSemantic(null)}
                    className="cursor-pointer text-xs font-medium text-muted-foreground hover:text-foreground hover:underline"
                  >
                    Limpar busca
                  </button>
                </div>

                {semanticSearchQuery.isLoading ? (
                  <div className="grid gap-px bg-border sm:grid-cols-2 lg:grid-cols-3">
                    {Array.from({ length: 3 }).map((_, i) => (
                      <div key={i} className="h-48 animate-pulse bg-secondary" />
                    ))}
                  </div>
                ) : (semanticSearchQuery.data?.items ?? []).length === 0 ? (
                  <p className="rounded-sm border border-border bg-secondary p-4 text-sm text-muted-foreground">
                    Nenhum perfume correspondeu à descrição com os filtros atuais.
                  </p>
                ) : (
                  <ul className="grid gap-px border border-border bg-border sm:grid-cols-2 lg:grid-cols-3">
                    {(semanticSearchQuery.data?.items ?? []).map((item) => (
                      <RecommendationCard
                        key={item.perfume_id}
                        item={item}
                        inCollection={collectionByPerfumeId.get(item.perfume_id)}
                        saving={upsertCollectionMutation.isPending}
                        onQuickSave={(perfumeId, status) =>
                          upsertCollectionMutation.mutate({ perfume_id: perfumeId, status })
                        }
                      />
                    ))}
                  </ul>
                )}
              </div>
            ) : null}
          </section>

          <section className="space-y-4 border-t border-border pt-8">
            <div className="flex flex-col gap-4 lg:flex-row lg:items-end lg:justify-between">
              <div className="space-y-1">
                <h2 className="text-lg font-bold tracking-tight">Para Você</h2>
                <p className="text-sm text-muted-foreground">
                  Perfil baseado em{" "}
                  <strong className="tabular-nums text-foreground">
                    {forYouData?.profile_perfumes_count ?? 0}
                  </strong>{" "}
                  perfume(s) avaliado(s), re-ranqueado por oportunidade de preço histórico.
                </p>
                {(forYouData?.preferred_notes ?? []).length > 0 ||
                (forYouData?.avoided_notes ?? []).length > 0 ? (
                  <div className="flex flex-wrap gap-1.5 pt-1">
                    {(forYouData?.preferred_notes ?? []).map((note) => (
                      <Badge key={`pref-${note}`} variant="success">
                        + {note}
                      </Badge>
                    ))}
                    {(forYouData?.avoided_notes ?? []).map((note) => (
                      <Badge key={`avoid-${note}`} variant="destructive">
                        - {note}
                      </Badge>
                    ))}
                  </div>
                ) : null}
              </div>

              <form
                onSubmit={handleForYouPriceFilter}
                className="flex flex-wrap items-end gap-3"
              >
                <div className="space-y-1">
                  <Label htmlFor={fyPriceId}>Preço máx. (R$)</Label>
                  <Input
                    id={fyPriceId}
                    type="text"
                    inputMode="decimal"
                    placeholder="Ex.: 350,00"
                    value={forYouMaxPrice}
                    onChange={(event) => setForYouMaxPrice(event.target.value)}
                    className="w-32"
                  />
                </div>
                <Button type="submit" variant="outline" size="default">
                  Filtrar
                </Button>
                <label
                  htmlFor={fyAvoidId}
                  className="inline-flex min-h-10 cursor-pointer items-center gap-2 text-xs text-foreground"
                >
                  <input
                    id={fyAvoidId}
                    type="checkbox"
                    checked={excludeAvoided}
                    onChange={(event) => setExcludeAvoided(event.target.checked)}
                    className="h-4 w-4 accent-[#ff4f00]"
                  />
                  <span>Excluir notas evitadas</span>
                </label>
              </form>
            </div>

            {forYouQuery.isError ? (
              <StatusBanner tone="error">{(forYouQuery.error as Error).message}</StatusBanner>
            ) : forYouQuery.isLoading ? (
              <div className="grid gap-px bg-border sm:grid-cols-2 lg:grid-cols-3">
                {Array.from({ length: 6 }).map((_, i) => (
                  <div key={i} className="h-52 animate-pulse bg-secondary" />
                ))}
              </div>
            ) : (forYouData?.items ?? []).length === 0 ? (
              <div className="rounded-sm border border-border bg-secondary p-8 text-center">
                <p className="text-base font-semibold">Nenhuma recomendação disponível ainda</p>
                <p className="mt-1 text-sm text-muted-foreground">
                  Adicione e avalie alguns perfumes na aba &ldquo;Minha Coleção&rdquo; ou configure
                  suas notas favoritas para personalizar o feed.
                </p>
                <Button
                  type="button"
                  size="sm"
                  onClick={() => setActiveTab("collection")}
                  className="mt-4"
                >
                  Ir para Minha Coleção
                </Button>
              </div>
            ) : (
              <ul className="grid gap-px border border-border bg-border sm:grid-cols-2 lg:grid-cols-3">
                {(forYouData?.items ?? []).map((item) => (
                  <RecommendationCard
                    key={item.perfume_id}
                    item={item}
                    inCollection={collectionByPerfumeId.get(item.perfume_id)}
                    saving={upsertCollectionMutation.isPending}
                    onQuickSave={(perfumeId, status) =>
                      upsertCollectionMutation.mutate({ perfume_id: perfumeId, status })
                    }
                  />
                ))}
              </ul>
            )}
          </section>
        </TabsContent>

        {/* Tab 2: My Collection CRUD */}
        <TabsContent value="collection" className="space-y-8">
          <form
            onSubmit={handleAddCollectionSubmit}
            className="space-y-4 rounded-sm border border-border bg-secondary p-4 sm:p-5"
          >
            <h2 className="text-sm font-semibold uppercase tracking-wide text-foreground">
              Adicionar ou atualizar perfume na coleção
            </h2>

            <div className="grid gap-4 lg:grid-cols-2">
              <div className="relative space-y-1.5">
                <Label htmlFor={pickerId}>
                  Buscar perfume <span aria-hidden="true">*</span>
                </Label>
                {selectedPerfume ? (
                  <div className="flex min-h-10 items-center justify-between gap-2 rounded-sm border border-foreground bg-card px-3 py-1.5 text-sm">
                    <span>
                      <strong>{selectedPerfume.name}</strong> · {selectedPerfume.brand.name}
                    </span>
                    <button
                      type="button"
                      onClick={() => {
                        setSelectedPerfume(null);
                        setPickerSearch("");
                      }}
                      className="cursor-pointer text-xs font-semibold text-primary hover:underline"
                    >
                      Trocar
                    </button>
                  </div>
                ) : (
                  <>
                    <Input
                      id={pickerId}
                      type="search"
                      autoCorrect="off"
                      autoCapitalize="none"
                      spellCheck={false}
                      placeholder="Digite nome ou marca (ex.: Sauvage, Malbec)..."
                      value={pickerSearch}
                      onChange={(event) => setPickerSearch(event.target.value)}
                    />
                    {debouncedPicker.length >= 2 &&
                    pickerQuery.data &&
                    pickerQuery.data.length > 0 ? (
                      <ul className="absolute right-0 left-0 z-20 mt-1 divide-y divide-border rounded-sm border border-foreground bg-card">
                        {pickerQuery.data.map((perfume) => (
                          <li key={perfume.id}>
                            <button
                              type="button"
                              onClick={() => {
                                setSelectedPerfume(perfume);
                                setPickerSearch(`${perfume.brand.name} ${perfume.name}`);
                              }}
                              className="flex w-full cursor-pointer items-center justify-between px-3 py-2 text-left text-sm hover:bg-secondary"
                            >
                              <span>
                                <strong>{perfume.name}</strong>
                                <span className="ml-2 text-xs text-muted-foreground">
                                  {perfume.brand.name}
                                </span>
                              </span>
                              <span className="text-xs text-muted-foreground">
                                {perfume.concentration}
                              </span>
                            </button>
                          </li>
                        ))}
                      </ul>
                    ) : null}
                  </>
                )}
              </div>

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
            </div>

            {colStatus !== "disliked" ? (
              <fieldset className="space-y-1.5">
                <legend className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
                  Avaliação pessoal (1 a 5)
                </legend>
                <div className="flex flex-wrap items-center gap-1.5">
                  {[1, 2, 3, 4, 5].map((value) => {
                    const active = colRating !== null && value <= colRating;
                    return (
                      <button
                        key={value}
                        type="button"
                        aria-label={`Nota ${value} de 5`}
                        aria-pressed={colRating === value}
                        onClick={() => setColRating(value)}
                        className="inline-flex h-10 w-10 cursor-pointer items-center justify-center rounded-sm border border-border bg-card hover:bg-accent"
                      >
                        <Star
                          className={`h-4 w-4 ${active ? "fill-primary text-primary" : "text-muted-foreground"}`}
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
                rows={2}
                value={colNotes}
                onChange={(event) => setColNotes(event.target.value)}
                placeholder="Ex.: ótima fixação no frio, projeção moderada..."
                className="w-full rounded-sm border border-input bg-card px-3 py-2 text-sm text-foreground placeholder:text-muted-foreground"
              />
            </div>

            <div className="flex justify-end">
              <Button type="submit" disabled={upsertCollectionMutation.isPending}>
                <Plus className="h-4 w-4" aria-hidden="true" />
                <span>
                  {upsertCollectionMutation.isPending ? "Salvando..." : "Salvar na coleção"}
                </span>
              </Button>
            </div>
          </form>

          {collectionQuery.isError ? (
            <StatusBanner tone="error">{(collectionQuery.error as Error).message}</StatusBanner>
          ) : collectionQuery.isLoading ? (
            <div className="h-32 animate-pulse bg-secondary" />
          ) : collectionItems.length === 0 ? (
            <div className="rounded-sm border border-border bg-secondary p-8 text-center text-sm text-muted-foreground">
              Você ainda não adicionou nenhum perfume à sua coleção.
            </div>
          ) : (
            <ul className="divide-y divide-border rounded-sm border border-border bg-card">
              {collectionItems.map((entry) => (
                <li
                  key={entry.id}
                  className="flex flex-col gap-4 p-4 sm:flex-row sm:items-center sm:justify-between"
                >
                  <div className="min-w-0 space-y-1">
                    <p className="text-[11px] font-semibold uppercase tracking-wide text-muted-foreground">
                      {entry.brand_name}
                      {entry.concentration ? ` · ${entry.concentration}` : ""}
                    </p>
                    <Link
                      to={`/perfumes/${entry.perfume_id}`}
                      className="block text-base font-bold hover:text-primary hover:underline"
                    >
                      {entry.perfume_name}
                    </Link>
                    {entry.personal_notes ? (
                      <p className="text-xs text-muted-foreground">{entry.personal_notes}</p>
                    ) : null}
                  </div>

                  <div className="flex flex-wrap items-center gap-3">
                    <Select
                      aria-label={`Status de ${entry.perfume_name}`}
                      value={entry.status}
                      onChange={(event) => {
                        const nextStatus = event.target.value as CollectionStatus;
                        upsertCollectionMutation.mutate({
                          perfume_id: entry.perfume_id,
                          status: nextStatus,
                          rating: nextStatus === "disliked" ? null : entry.rating ?? null,
                          personal_notes: entry.personal_notes ?? null,
                        });
                      }}
                      className="w-40"
                    >
                      <option value="owned">Na coleção</option>
                      <option value="tested">Testado</option>
                      <option value="wishlist">Lista de desejos</option>
                      <option value="disliked">Não gostei</option>
                    </Select>

                    {entry.status !== "disliked" ? (
                      <div className="flex items-center gap-0.5" role="group" aria-label={`Nota de ${entry.perfume_name}`}>
                        {[1, 2, 3, 4, 5].map((value) => (
                          <button
                            key={value}
                            type="button"
                            aria-label={`Definir nota ${value} de 5 para ${entry.perfume_name}`}
                            aria-pressed={entry.rating === value}
                            onClick={() =>
                              upsertCollectionMutation.mutate({
                                perfume_id: entry.perfume_id,
                                status: entry.status,
                                rating: value,
                                personal_notes: entry.personal_notes ?? null,
                              })
                            }
                            className="inline-flex h-8 w-8 cursor-pointer items-center justify-center rounded-sm hover:bg-secondary"
                          >
                            <Star
                              className={`h-4 w-4 ${
                                entry.rating !== null && entry.rating !== undefined && value <= entry.rating
                                  ? "fill-primary text-primary"
                                  : "text-muted-foreground"
                              }`}
                              aria-hidden="true"
                            />
                          </button>
                        ))}
                      </div>
                    ) : null}

                    <Button
                      type="button"
                      variant="ghost"
                      size="icon"
                      aria-label={`Remover ${entry.perfume_name} da coleção`}
                      disabled={deleteCollectionMutation.isPending}
                      onClick={() => deleteCollectionMutation.mutate(entry.perfume_id)}
                    >
                      <Trash2 className="h-4 w-4 text-destructive" aria-hidden="true" />
                    </Button>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </TabsContent>

        {/* Tab 3: Note preferences */}
        <TabsContent value="notes" className="space-y-8">
          <form
            onSubmit={handleAddNoteSubmit}
            className="grid gap-3 rounded-sm border border-border bg-secondary p-4 sm:grid-cols-12 sm:items-end sm:p-5"
          >
            <div className="space-y-1.5 sm:col-span-5">
              <Label htmlFor={noteNameId}>Nota olfativa</Label>
              <Input
                id={noteNameId}
                required
                minLength={2}
                placeholder="Ex.: baunilha, oud, bergamota, couro"
                value={noteName}
                onChange={(event) => setNoteName(event.target.value)}
              />
            </div>

            <div className="space-y-1.5 sm:col-span-3">
              <Label htmlFor={noteTypeId}>Preferência</Label>
              <Select
                id={noteTypeId}
                value={notePrefType}
                onChange={(event) => setNotePrefType(event.target.value as NotePreferenceType)}
              >
                <option value="preferred">Preferida</option>
                <option value="avoided">Evitada</option>
              </Select>
            </div>

            <div className="space-y-1.5 sm:col-span-2">
              <Label htmlFor={noteWeightId}>Peso (0,1–5,0)</Label>
              <Input
                id={noteWeightId}
                type="text"
                inputMode="decimal"
                value={noteWeight}
                onChange={(event) => setNoteWeight(event.target.value)}
              />
            </div>

            <div className="sm:col-span-2">
              <Button type="submit" className="w-full" disabled={upsertNoteMutation.isPending}>
                <Plus className="h-4 w-4" aria-hidden="true" />
                <span>Salvar</span>
              </Button>
            </div>
          </form>

          {notePrefsQuery.isError ? (
            <StatusBanner tone="error">{(notePrefsQuery.error as Error).message}</StatusBanner>
          ) : (
            <div className="grid gap-6 md:grid-cols-2">
              <section className="space-y-3">
                <h2 className="text-sm font-semibold uppercase tracking-wide text-emerald-800">
                  Notas preferidas ({preferredNotes.length})
                </h2>
                {preferredNotes.length === 0 ? (
                  <p className="rounded-sm border border-border bg-secondary p-4 text-sm text-muted-foreground">
                    Nenhuma nota preferida cadastrada.
                  </p>
                ) : (
                  <ul className="divide-y divide-border rounded-sm border border-border bg-card">
                    {preferredNotes.map((pref) => (
                      <li key={pref.id} className="flex items-center justify-between gap-3 p-3.5">
                        <div>
                          <p className="font-semibold">{pref.note_name}</p>
                          <p className="tabular-nums text-xs text-muted-foreground">
                            Peso {pref.weight.toFixed(1).replace(".", ",")}
                          </p>
                        </div>
                        <Button
                          type="button"
                          variant="ghost"
                          size="icon"
                          aria-label={`Remover nota preferida ${pref.note_name}`}
                          onClick={() => deleteNoteMutation.mutate(pref.id)}
                        >
                          <Trash2 className="h-4 w-4 text-destructive" aria-hidden="true" />
                        </Button>
                      </li>
                    ))}
                  </ul>
                )}
              </section>

              <section className="space-y-3">
                <h2 className="text-sm font-semibold uppercase tracking-wide text-destructive">
                  Notas evitadas ({avoidedNotes.length})
                </h2>
                {avoidedNotes.length === 0 ? (
                  <p className="rounded-sm border border-border bg-secondary p-4 text-sm text-muted-foreground">
                    Nenhuma nota evitada cadastrada.
                  </p>
                ) : (
                  <ul className="divide-y divide-border rounded-sm border border-border bg-card">
                    {avoidedNotes.map((pref) => (
                      <li key={pref.id} className="flex items-center justify-between gap-3 p-3.5">
                        <div>
                          <p className="font-semibold">{pref.note_name}</p>
                          <p className="tabular-nums text-xs text-muted-foreground">
                            Peso {pref.weight.toFixed(1).replace(".", ",")}
                          </p>
                        </div>
                        <Button
                          type="button"
                          variant="ghost"
                          size="icon"
                          aria-label={`Remover nota evitada ${pref.note_name}`}
                          onClick={() => deleteNoteMutation.mutate(pref.id)}
                        >
                          <Trash2 className="h-4 w-4 text-destructive" aria-hidden="true" />
                        </Button>
                      </li>
                    ))}
                  </ul>
                )}
              </section>
            </div>
          )}
        </TabsContent>
      </Tabs>
    </div>
  );
}
