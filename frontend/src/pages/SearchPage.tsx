import { useQuery } from "@tanstack/react-query";
import { ArrowRight, ChevronLeft, ChevronRight, Plus, Search, X } from "lucide-react";
import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";

import { apiClient } from "@/api/client";
import { extractApiError } from "@/api/helpers";
import { CreatePerfumeModal } from "@/components/perfume/CreatePerfumeModal";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select } from "@/components/ui/select";
import { StatusBanner } from "@/components/ui/status-banner";
import { formatCurrencyCents, formatGender } from "@/lib/format";
import { useDocumentTitle } from "@/lib/useDocumentTitle";

const PAGE_SIZE = 18;
const CONCENTRATIONS = ["EDT", "EDP", "Parfum", "Extrait", "Deo Colônia", "Colônia"];

export function SearchPage() {
  useDocumentTitle("Explorar Catálogo");

  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const qParam = searchParams.get("q") ?? "";
  const brandParam = searchParams.get("brand") ?? "";
  const concentrationParam = searchParams.get("concentration") ?? "";
  const genderParam = searchParams.get("gender") ?? "";
  const noteParam = searchParams.get("note") ?? "";
  const pageParam = Math.max(1, Number.parseInt(searchParams.get("page") ?? "1", 10) || 1);

  const [queryInput, setQueryInput] = useState(qParam);
  const [debouncedQuery, setDebouncedQuery] = useState(qParam);
  const [noteInput, setNoteInput] = useState(noteParam);
  const [showSuggestions, setShowSuggestions] = useState(false);
  const [createModalOpen, setCreateModalOpen] = useState(false);

  const searchContainerRef = useRef<HTMLDivElement>(null);
  const qInputId = useId();
  const brandSelectId = useId();
  const concSelectId = useId();
  const genderSelectId = useId();
  const noteInputId = useId();
  const listboxId = useId();

  useEffect(() => {
    setQueryInput(qParam);
  }, [qParam]);

  useEffect(() => {
    setNoteInput(noteParam);
  }, [noteParam]);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setDebouncedQuery(queryInput.trim());
    }, 250);
    return () => window.clearTimeout(timer);
  }, [queryInput]);

  useEffect(() => {
    const handlePointerDown = (event: PointerEvent) => {
      if (
        searchContainerRef.current &&
        !searchContainerRef.current.contains(event.target as Node)
      ) {
        setShowSuggestions(false);
      }
    };
    document.addEventListener("pointerdown", handlePointerDown);
    return () => document.removeEventListener("pointerdown", handlePointerDown);
  }, []);

  const brandsQuery = useQuery({
    queryKey: ["brands"],
    queryFn: async () => {
      const { data, error } = await apiClient.GET("/api/brands");
      if (error || !data) {
        throw new Error(extractApiError(error, "Não foi possível carregar as marcas."));
      }
      return data;
    },
    staleTime: 5 * 60_000,
  });

  const autocompleteQuery = useQuery({
    queryKey: ["perfumes-autocomplete", debouncedQuery],
    queryFn: async () => {
      const { data, error } = await apiClient.GET("/api/perfumes/search", {
        params: {
          query: { q: debouncedQuery, limit: 6, offset: 0 },
        },
      });
      if (error || !data) return [];
      return data.items;
    },
    enabled: showSuggestions && debouncedQuery.length >= 2,
    staleTime: 30_000,
  });

  const searchQuery = useQuery({
    queryKey: [
      "perfumes-search",
      qParam,
      brandParam,
      concentrationParam,
      genderParam,
      noteParam,
      pageParam,
    ],
    queryFn: async () => {
      const { data, error } = await apiClient.GET("/api/perfumes/search", {
        params: {
          query: {
            q: qParam || undefined,
            brand: brandParam || undefined,
            concentration: concentrationParam || undefined,
            gender: genderParam || undefined,
            note: noteParam || undefined,
            limit: PAGE_SIZE,
            offset: (pageParam - 1) * PAGE_SIZE,
          },
        },
      });
      if (error || !data) {
        throw new Error(extractApiError(error, "Erro ao buscar perfumes no catálogo."));
      }
      return data;
    },
  });

  const updateParams = (patch: Record<string, string | null>, resetPage = true) => {
    const next = new URLSearchParams(searchParams);
    for (const [key, value] of Object.entries(patch)) {
      if (value && value.trim()) {
        next.set(key, value.trim());
      } else {
        next.delete(key);
      }
    }
    if (resetPage) next.delete("page");
    setSearchParams(next);
  };

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setShowSuggestions(false);
    updateParams({
      q: queryInput,
      note: noteInput,
    });
  };

  const handleClearFilters = () => {
    setQueryInput("");
    setNoteInput("");
    setShowSuggestions(false);
    setSearchParams(new URLSearchParams());
  };

  const hasFilters = Boolean(
    qParam || brandParam || concentrationParam || genderParam || noteParam,
  );
  const total = searchQuery.data?.total ?? 0;
  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE));
  const items = searchQuery.data?.items ?? [];

  return (
    <div className="space-y-8">
      <section className="flex flex-col gap-4 border-b border-border pb-6 sm:flex-row sm:items-end sm:justify-between">
        <div className="space-y-2">
          <h1 className="text-3xl font-bold tracking-tight sm:text-4xl">
            Catálogo de Perfumes e Histórico de Preços
          </h1>
          <p className="max-w-3xl text-sm text-muted-foreground sm:text-base">
            Busque por nome, marca ou nota olfativa com correspondência fuzzy, compare preços à vista
            entre lojas nacionais e marketplaces e acompanhe a evolução histórica de cada variante.
          </p>
        </div>
        <Button
          type="button"
          variant="outline"
          size="sm"
          onClick={() => setCreateModalOpen(true)}
          className="shrink-0 self-start sm:self-auto"
        >
          <Plus className="h-4 w-4" aria-hidden="true" />
          <span>Cadastrar perfume</span>
        </Button>
      </section>

      <search>
        <form
          onSubmit={handleSubmit}
          aria-label="Busca e filtros do catálogo"
          className="space-y-4 rounded-sm border border-border bg-secondary p-4 sm:p-5"
        >
          <div className="flex flex-col gap-3 sm:flex-row sm:items-end">
            <div ref={searchContainerRef} className="relative flex-1 space-y-1.5">
              <Label htmlFor={qInputId}>Perfume ou marca</Label>
              <div className="relative">
                <Search
                  className="pointer-events-none absolute top-1/2 left-3 h-4 w-4 -translate-y-1/2 text-muted-foreground"
                  aria-hidden="true"
                />
                <Input
                  id={qInputId}
                  name="q"
                  type="search"
                  value={queryInput}
                  autoCorrect="off"
                  autoCapitalize="none"
                  spellCheck={false}
                  autoComplete="off"
                  placeholder="Ex.: Sauvage, Malbec, Club de Nuit, Granado..."
                  aria-expanded={showSuggestions && (autocompleteQuery.data?.length ?? 0) > 0}
                  aria-controls={listboxId}
                  onFocus={() => setShowSuggestions(true)}
                  onChange={(event) => {
                    setQueryInput(event.target.value);
                    setShowSuggestions(true);
                  }}
                  onKeyDown={(event) => {
                    if (event.nativeEvent.isComposing) return;
                    if (event.key === "Escape") {
                      setShowSuggestions(false);
                    }
                  }}
                  className="pl-9"
                />
              </div>

              {showSuggestions &&
              debouncedQuery.length >= 2 &&
              autocompleteQuery.data &&
              autocompleteQuery.data.length > 0 ? (
                <ul
                  id={listboxId}
                  aria-label="Sugestões do catálogo"
                  className="absolute right-0 left-0 z-20 mt-1 divide-y divide-border rounded-sm border border-foreground bg-card"
                >
                  {autocompleteQuery.data.map((suggestion) => (
                    <li key={suggestion.id}>
                      <Link
                        to={`/perfumes/${suggestion.id}`}
                        onClick={() => setShowSuggestions(false)}
                        className="flex items-center justify-between gap-3 px-3 py-2.5 text-sm transition-colors hover:bg-secondary"
                      >
                        <div className="min-w-0">
                          <span className="font-semibold text-foreground">{suggestion.name}</span>
                          <span className="ml-2 text-xs text-muted-foreground">
                            {suggestion.brand.name}
                            {suggestion.concentration ? ` · ${suggestion.concentration}` : ""}
                          </span>
                        </div>
                        <span className="tabular-nums shrink-0 text-xs font-semibold text-foreground">
                          {formatCurrencyCents(suggestion.best_price_cash_cents)}
                        </span>
                      </Link>
                    </li>
                  ))}
                </ul>
              ) : null}
            </div>

            <Button type="submit" className="sm:w-auto">
              <Search className="h-4 w-4" aria-hidden="true" />
              <span>Buscar</span>
            </Button>
          </div>

          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <div className="space-y-1.5">
              <Label htmlFor={brandSelectId}>Marca</Label>
              <Select
                id={brandSelectId}
                name="brand"
                value={brandParam}
                onChange={(event) => updateParams({ brand: event.target.value })}
              >
                <option value="">Todas as marcas</option>
                {(brandsQuery.data ?? []).map((brand) => (
                  <option key={brand.id} value={brand.slug}>
                    {brand.name}
                  </option>
                ))}
              </Select>
            </div>

            <div className="space-y-1.5">
              <Label htmlFor={concSelectId}>Concentração</Label>
              <Select
                id={concSelectId}
                name="concentration"
                value={concentrationParam}
                onChange={(event) => updateParams({ concentration: event.target.value })}
              >
                <option value="">Todas</option>
                {CONCENTRATIONS.map((conc) => (
                  <option key={conc} value={conc}>
                    {conc}
                  </option>
                ))}
              </Select>
            </div>

            <div className="space-y-1.5">
              <Label htmlFor={genderSelectId}>Gênero</Label>
              <Select
                id={genderSelectId}
                name="gender"
                value={genderParam}
                onChange={(event) => updateParams({ gender: event.target.value })}
              >
                <option value="">Todos</option>
                <option value="masculine">Masculino</option>
                <option value="feminine">Feminino</option>
                <option value="unisex">Unissex</option>
              </Select>
            </div>

            <div className="space-y-1.5">
              <Label htmlFor={noteInputId}>Nota olfativa</Label>
              <Input
                id={noteInputId}
                name="note"
                value={noteInput}
                autoCorrect="off"
                autoCapitalize="none"
                spellCheck={false}
                placeholder="Ex.: baunilha, oud, bergamota"
                onChange={(event) => setNoteInput(event.target.value)}
                onBlur={() => {
                  if (noteInput.trim() !== noteParam) {
                    updateParams({ note: noteInput });
                  }
                }}
              />
            </div>
          </div>

          {hasFilters ? (
            <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border pt-3">
              <p className="text-xs text-muted-foreground">
                Filtros ativos:{" "}
                {[
                  qParam ? `busca "${qParam}"` : null,
                  brandParam ? `marca "${brandParam}"` : null,
                  concentrationParam ? `concentração "${concentrationParam}"` : null,
                  genderParam ? `gênero "${formatGender(genderParam)}"` : null,
                  noteParam ? `nota "${noteParam}"` : null,
                ]
                  .filter(Boolean)
                  .join(" · ")}
              </p>
              <Button type="button" variant="ghost" size="sm" onClick={handleClearFilters}>
                <X className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Limpar filtros</span>
              </Button>
            </div>
          ) : null}
        </form>
      </search>

      <section className="space-y-4">
        <div className="flex items-baseline justify-between gap-4 border-b border-border pb-2">
          <h2 className="text-sm font-semibold uppercase tracking-wide text-muted-foreground">
            Resultados do catálogo
          </h2>
          <p className="tabular-nums text-sm text-muted-foreground" role="status" aria-live="polite">
            {searchQuery.isLoading
              ? "Carregando..."
              : `${total} ${total === 1 ? "perfume encontrado" : "perfumes encontrados"}`}
          </p>
        </div>

        {searchQuery.isError ? (
          <StatusBanner tone="error">
            {(searchQuery.error as Error).message}
          </StatusBanner>
        ) : null}

        {searchQuery.isLoading ? (
          <div className="grid gap-px bg-border sm:grid-cols-2 lg:grid-cols-3">
            {Array.from({ length: 6 }).map((_, index) => (
              <div key={index} className="h-52 animate-pulse bg-secondary" />
            ))}
          </div>
        ) : items.length === 0 ? (
          <div className="rounded-sm border border-border bg-secondary p-8 text-center">
            <p className="text-base font-semibold">Nenhum perfume encontrado</p>
            <p className="mt-1 text-sm text-muted-foreground">
              Tente outro termo, remova algum filtro ou limpe a busca para explorar todo o catálogo.
            </p>
            <div className="mt-4 flex flex-wrap justify-center gap-2">
              <Button type="button" size="sm" onClick={() => setCreateModalOpen(true)}>
                <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Cadastrar perfume</span>
              </Button>
              {hasFilters ? (
                <Button type="button" variant="outline" size="sm" onClick={handleClearFilters}>
                  Limpar filtros
                </Button>
              ) : null}
            </div>
          </div>
        ) : (
          <ul className="grid gap-px border border-border bg-border sm:grid-cols-2 lg:grid-cols-3">
            {items.map((perfume) => (
              <li
                key={perfume.id}
                className="flex flex-col justify-between bg-card p-5 transition-colors hover:bg-[#fafafa]"
              >
                <div className="space-y-3">
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0">
                      <p className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
                        {perfume.brand.name}
                        {perfume.brand.country ? ` · ${perfume.brand.country}` : ""}
                      </p>
                      <h3 className="mt-1 text-lg font-bold leading-snug tracking-tight">
                        <Link
                          to={`/perfumes/${perfume.id}`}
                          className="hover:text-primary hover:underline"
                        >
                          {perfume.name}
                        </Link>
                      </h3>
                    </div>
                    {perfume.concentration ? (
                      <Badge variant="outline" className="shrink-0">
                        {perfume.concentration}
                      </Badge>
                    ) : null}
                  </div>

                  <p className="tabular-nums text-xs text-muted-foreground">
                    {formatGender(perfume.gender)}
                    {perfume.release_year ? ` · ${perfume.release_year}` : ""}
                    {` · ${perfume.variants_count} ${
                      perfume.variants_count === 1 ? "variante" : "variantes"
                    }`}
                  </p>

                  {(perfume.accords ?? []).length > 0 ? (
                    <div className="flex flex-wrap gap-1.5">
                      {(perfume.accords ?? []).slice(0, 4).map((accord) => (
                        <Badge key={accord} variant="secondary">
                          {accord}
                        </Badge>
                      ))}
                    </div>
                  ) : null}
                </div>

                <div className="mt-5 flex items-end justify-between gap-3 border-t border-border pt-4">
                  <div>
                    <p className="text-[11px] font-semibold uppercase tracking-wide text-muted-foreground">
                      Melhor preço à vista
                    </p>
                    <p className="tabular-nums text-xl font-bold tracking-tight text-foreground">
                      {perfume.best_price_cash_cents
                        ? formatCurrencyCents(perfume.best_price_cash_cents)
                        : "Sem oferta"}
                    </p>
                  </div>

                  <div className="flex flex-col items-end gap-1.5 sm:flex-row sm:items-center">
                    <Button asChild variant="outline" size="sm">
                      <Link to={`/perfumes/${perfume.id}?live=1`}>Buscar ofertas</Link>
                    </Button>
                    <Link
                      to={`/perfumes/${perfume.id}`}
                      aria-label={`Ver histórico de ${perfume.brand.name} ${perfume.name}`}
                      className="inline-flex min-h-8 items-center gap-1 px-1.5 text-xs font-semibold text-primary hover:underline"
                    >
                      <span>Histórico</span>
                      <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
                    </Link>
                  </div>
                </div>
              </li>
            ))}
          </ul>
        )}

        {totalPages > 1 ? (
          <nav
            aria-label="Paginação de resultados"
            className="flex items-center justify-between border-t border-border pt-4"
          >
            <p className="tabular-nums text-xs text-muted-foreground">
              Página {pageParam} de {totalPages}
            </p>
            <div className="flex items-center gap-2">
              <Button
                type="button"
                variant="outline"
                size="sm"
                disabled={pageParam <= 1}
                onClick={() => updateParams({ page: String(pageParam - 1) }, false)}
              >
                <ChevronLeft className="h-4 w-4" aria-hidden="true" />
                <span>Anterior</span>
              </Button>
              <Button
                type="button"
                variant="outline"
                size="sm"
                disabled={pageParam >= totalPages}
                onClick={() => updateParams({ page: String(pageParam + 1) }, false)}
              >
                <span>Próxima</span>
                <ChevronRight className="h-4 w-4" aria-hidden="true" />
              </Button>
            </div>
          </nav>
        ) : null}
      </section>

      <CreatePerfumeModal
        open={createModalOpen}
        onClose={() => setCreateModalOpen(false)}
        brands={brandsQuery.data ?? []}
        initialName={qParam || queryInput}
        onCreated={(perfumeId) => navigate(`/perfumes/${perfumeId}`)}
      />
    </div>
  );
}
