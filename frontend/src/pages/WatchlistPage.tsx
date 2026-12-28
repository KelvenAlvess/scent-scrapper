import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Bell,
  Check,
  Pencil,
  RefreshCw,
  Send,
  Trash2,
  TrendingDown,
  X,
} from "lucide-react";
import { useId, useMemo, useState, type FormEvent } from "react";
import { Link } from "react-router";

import { apiClient } from "@/api/client";
import { extractApiError, type WatchlistItemRead } from "@/api/helpers";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { StatusBanner } from "@/components/ui/status-banner";
import {
  formatCentsToInput,
  formatChannel,
  formatCurrencyCents,
  formatDateTime,
  formatEventType,
  formatPackagingType,
  parseReaisToCents,
} from "@/lib/format";
import { useDocumentTitle } from "@/lib/useDocumentTitle";

export function WatchlistPage() {
  useDocumentTitle("Watchlist & Alertas");
  const queryClient = useQueryClient();

  const [activeOnly, setActiveOnly] = useState(false);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editingTarget, setEditingTarget] = useState("");
  const [feedback, setFeedback] = useState<{
    tone: "success" | "error" | "info";
    message: string;
  } | null>(null);
  const [refreshErrors, setRefreshErrors] = useState<
    Array<{ store_slug: string; url: string; message: string }>
  >([]);

  const activeOnlyId = useId();
  const notificationsHeadingId = useId();

  const watchlistQuery = useQuery({
    queryKey: ["watchlist", activeOnly],
    queryFn: async () => {
      const { data, error } = await apiClient.GET("/api/watchlist", {
        params: {
          query: { active_only: activeOnly },
        },
      });
      if (error || !data) {
        throw new Error(extractApiError(error, "Não foi possível carregar a Watchlist."));
      }
      return data;
    },
  });

  const notificationsQuery = useQuery({
    queryKey: ["notifications"],
    queryFn: async () => {
      const { data, error } = await apiClient.GET("/api/notifications", {
        params: {
          query: { limit: 50 },
        },
      });
      if (error || !data) {
        throw new Error(
          extractApiError(error, "Não foi possível carregar o histórico de notificações."),
        );
      }
      return data;
    },
  });

  const updateMutation = useMutation({
    mutationFn: async (payload: {
      id: string;
      target_price_cents?: number | null;
      notify_all_time_low?: boolean;
      is_active?: boolean;
    }) => {
      const { id, ...body } = payload;
      const { data, error } = await apiClient.PATCH("/api/watchlist/{item_id}", {
        params: { path: { item_id: id } },
        body,
      });
      if (error || !data) {
        throw new Error(extractApiError(error, "Não foi possível atualizar o item."));
      }
      return data;
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["watchlist"] });
      setEditingId(null);
      setFeedback({ tone: "success", message: "Configuração da Watchlist atualizada." });
    },
    onError: (err) => {
      setFeedback({ tone: "error", message: (err as Error).message });
    },
  });

  const deleteMutation = useMutation({
    mutationFn: async (itemId: string) => {
      const { error } = await apiClient.DELETE("/api/watchlist/{item_id}", {
        params: { path: { item_id: itemId } },
      });
      if (error) {
        throw new Error(extractApiError(error, "Não foi possível remover o item."));
      }
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["watchlist"] });
      setFeedback({ tone: "success", message: "Item removido da Watchlist." });
    },
    onError: (err) => {
      setFeedback({ tone: "error", message: (err as Error).message });
    },
  });

  const refreshMutation = useMutation({
    mutationFn: async (itemId: string) => {
      const { data, error } = await apiClient.POST("/api/watchlist/{item_id}/refresh", {
        params: { path: { item_id: itemId } },
      });
      if (error || !data) {
        throw new Error(extractApiError(error, "Falha ao atualizar preços desta variante."));
      }
      return data;
    },
    onSuccess: (result) => {
      queryClient.invalidateQueries({ queryKey: ["watchlist"] });
      queryClient.invalidateQueries({ queryKey: ["price-history", result.variant_id] });
      const errors = result.errors ?? [];
      setRefreshErrors(errors);
      if (errors.length > 0) {
        setFeedback({
          tone: "info",
          message: `${result.refreshed_count} anúncio(s) atualizado(s), com ${errors.length} aviso(s).`,
        });
      } else {
        setFeedback({
          tone: "success",
          message: `${result.refreshed_count} anúncio(s) atualizado(s) com sucesso.`,
        });
      }
    },
    onError: (err) => {
      setFeedback({ tone: "error", message: (err as Error).message });
    },
  });

  const testNotificationMutation = useMutation({
    mutationFn: async () => {
      const { data, error } = await apiClient.POST("/api/notifications/test", {
        body: {
          perfume_name: "Sauvage",
          brand_name: "Dior",
          volume_ml: 100,
          store_name: "Mercado Livre",
          url: "https://www.mercadolivre.com.br/",
          price_cash_cents: 49990,
          target_price_cents: 52000,
        },
      });
      if (error || !data) {
        throw new Error(extractApiError(error, "Falha ao publicar alerta de teste."));
      }
      return data;
    },
    onSuccess: (res) => {
      setFeedback({
        tone: "success",
        message: `${res.message} (routing key: ${res.routing_key})`,
      });
      window.setTimeout(() => {
        queryClient.invalidateQueries({ queryKey: ["notifications"] });
      }, 1500);
    },
    onError: (err) => {
      setFeedback({ tone: "error", message: (err as Error).message });
    },
  });

  const items = useMemo(() => watchlistQuery.data ?? [], [watchlistQuery.data]);
  const notifications = notificationsQuery.data ?? [];

  const summary = useMemo(() => {
    return {
      total: items.length,
      active: items.filter((item) => item.is_active).length,
      allTimeLow: items.filter((item) => item.is_all_time_low).length,
      targetReached: items.filter((item) => item.target_reached).length,
    };
  }, [items]);

  const startEditTarget = (item: WatchlistItemRead) => {
    setEditingId(item.id);
    setEditingTarget(formatCentsToInput(item.target_price_cents));
  };

  const handleSaveTarget = (event: FormEvent<HTMLFormElement>, item: WatchlistItemRead) => {
    event.preventDefault();
    const parsed = editingTarget.trim() ? parseReaisToCents(editingTarget) : null;
    if (editingTarget.trim() && parsed === null) {
      setFeedback({
        tone: "error",
        message: "Preço-alvo inválido. Informe um valor positivo como 399,90.",
      });
      return;
    }
    updateMutation.mutate({
      id: item.id,
      target_price_cents: parsed,
    });
  };

  return (
    <div className="space-y-8">
      <section className="flex flex-col gap-4 border-b border-border pb-6 sm:flex-row sm:items-end sm:justify-between">
        <div className="space-y-1">
          <h1 className="text-3xl font-bold tracking-tight">Watchlist &amp; Alertas</h1>
          <p className="max-w-2xl text-sm text-muted-foreground">
            Acompanhe variantes monitoradas, ajuste preços-alvo e valide o envio assíncrono de
            alertas por e-mail e ntfy via RabbitMQ.
          </p>
        </div>

        <Button
          type="button"
          onClick={() => testNotificationMutation.mutate()}
          disabled={testNotificationMutation.isPending}
        >
          <Send className="h-4 w-4" aria-hidden="true" />
          <span>
            {testNotificationMutation.isPending
              ? "Publicando teste..."
              : "Testar alerta (E-mail + ntfy)"}
          </span>
        </Button>
      </section>

      {feedback ? (
        <StatusBanner tone={feedback.tone}>
          <div className="flex items-start justify-between gap-2">
            <div className="space-y-1">
              <p>{feedback.message}</p>
              {refreshErrors.length > 0 ? (
                <ul className="list-disc space-y-0.5 pl-4 text-xs">
                  {refreshErrors.map((err, index) => (
                    <li key={`${err.store_slug}-${index}`}>
                      <span className="font-semibold">{err.store_slug}:</span> {err.message}
                    </li>
                  ))}
                </ul>
              ) : null}
            </div>
            <button
              type="button"
              onClick={() => {
                setFeedback(null);
                setRefreshErrors([]);
              }}
              className="cursor-pointer text-xs font-semibold underline"
            >
              Dispensar
            </button>
          </div>
        </StatusBanner>
      ) : null}

      {/* Summary KPIs */}
      <div className="grid gap-px border border-border bg-border sm:grid-cols-2 lg:grid-cols-4">
        <div className="bg-card p-4">
          <p className="text-[11px] font-semibold uppercase tracking-wide text-muted-foreground">
            Monitorados
          </p>
          <p className="tabular-nums mt-1 text-2xl font-bold">{summary.total}</p>
        </div>
        <div className="bg-card p-4">
          <p className="text-[11px] font-semibold uppercase tracking-wide text-muted-foreground">
            Ativos
          </p>
          <p className="tabular-nums mt-1 text-2xl font-bold">{summary.active}</p>
        </div>
        <div className="bg-card p-4">
          <p className="text-[11px] font-semibold uppercase tracking-wide text-muted-foreground">
            Em mínima histórica
          </p>
          <p className="tabular-nums mt-1 text-2xl font-bold text-emerald-700">
            {summary.allTimeLow}
          </p>
        </div>
        <div className="border-l-2 border-l-primary bg-card p-4">
          <p className="text-[11px] font-semibold uppercase tracking-wide text-muted-foreground">
            Alvos atingidos
          </p>
          <p className="tabular-nums mt-1 text-2xl font-bold text-primary">
            {summary.targetReached}
          </p>
        </div>
      </div>

      {/* Watchlist items */}
      <section className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border pb-2">
          <h2 className="text-sm font-semibold uppercase tracking-wide text-muted-foreground">
            Variantes monitoradas
          </h2>

          <label
            htmlFor={activeOnlyId}
            className="inline-flex cursor-pointer items-center gap-2 text-xs font-medium text-foreground"
          >
            <input
              id={activeOnlyId}
              type="checkbox"
              checked={activeOnly}
              onChange={(event) => setActiveOnly(event.target.checked)}
              className="h-4 w-4 accent-[#ff4f00]"
            />
            <span>Mostrar apenas ativos</span>
          </label>
        </div>

        {watchlistQuery.isError ? (
          <StatusBanner tone="error">{(watchlistQuery.error as Error).message}</StatusBanner>
        ) : watchlistQuery.isLoading ? (
          <div className="space-y-2">
            {Array.from({ length: 3 }).map((_, idx) => (
              <div key={idx} className="h-28 animate-pulse bg-secondary" />
            ))}
          </div>
        ) : items.length === 0 ? (
          <div className="rounded-sm border border-border bg-secondary p-8 text-center">
            <Bell className="mx-auto h-6 w-6 text-muted-foreground" aria-hidden="true" />
            <p className="mt-2 text-base font-semibold">Sua Watchlist está vazia</p>
            <p className="mt-1 text-sm text-muted-foreground">
              Abra qualquer perfume no catálogo, escolha uma variante e clique em &ldquo;Monitorar
              preço&rdquo; para acompanhar quedas automaticamente.
            </p>
            <Button asChild size="sm" className="mt-4">
              <Link to="/">Explorar catálogo</Link>
            </Button>
          </div>
        ) : (
          <ul className="divide-y divide-border rounded-sm border border-border bg-card">
            {items.map((item) => {
              const isEditing = editingId === item.id;
              const isRefreshingThis =
                refreshMutation.isPending && refreshMutation.variables === item.id;
              return (
                <li key={item.id} className="space-y-4 p-5">
                  <div className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
                    <div className="space-y-1.5">
                      <p className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
                        {item.brand_name}
                        {item.concentration ? ` · ${item.concentration}` : ""}
                      </p>
                      <h3 className="text-lg font-bold leading-snug">
                        <Link
                          to={`/perfumes/${item.perfume_id}?variant=${item.variant_id}`}
                          className="hover:text-primary hover:underline"
                        >
                          {item.perfume_name}
                        </Link>
                      </h3>
                      <p className="tabular-nums text-xs text-muted-foreground">
                        {item.volume_ml} ml · {formatPackagingType(item.packaging_type)} ·{" "}
                        {item.listings_count}{" "}
                        {item.listings_count === 1 ? "anúncio vinculado" : "anúncios vinculados"}
                      </p>

                      <div className="flex flex-wrap gap-1.5 pt-1">
                        {item.is_all_time_low ? (
                          <Badge variant="success">
                            <TrendingDown className="h-3 w-3" aria-hidden="true" />
                            Mínima histórica
                          </Badge>
                        ) : null}
                        {item.target_reached ? (
                          <Badge variant="default">Alvo atingido</Badge>
                        ) : null}
                        {!item.is_active ? <Badge variant="secondary">Pausado</Badge> : null}
                      </div>
                    </div>

                    <div className="grid grid-cols-3 gap-4 border-t border-border pt-3 sm:gap-6 lg:border-t-0 lg:pt-0">
                      <div>
                        <p className="text-[11px] font-semibold uppercase tracking-wide text-muted-foreground">
                          Atual
                        </p>
                        <p className="tabular-nums mt-0.5 text-lg font-bold">
                          {formatCurrencyCents(item.current_best_price_cents)}
                        </p>
                      </div>

                      <div>
                        <p className="text-[11px] font-semibold uppercase tracking-wide text-muted-foreground">
                          Mínima
                        </p>
                        <p className="tabular-nums mt-0.5 text-lg font-semibold text-muted-foreground">
                          {formatCurrencyCents(item.all_time_low_cents)}
                        </p>
                      </div>

                      <div>
                        <p className="text-[11px] font-semibold uppercase tracking-wide text-muted-foreground">
                          Preço-alvo
                        </p>
                        {isEditing ? (
                          <form
                            onSubmit={(event) => handleSaveTarget(event, item)}
                            className="mt-0.5 flex items-center gap-1"
                          >
                            <Input
                              type="text"
                              inputMode="decimal"
                              aria-label={`Novo preço-alvo em reais para ${item.perfume_name}`}
                              value={editingTarget}
                              autoFocus
                              onChange={(event) => setEditingTarget(event.target.value)}
                              className="min-h-8 w-24 px-2 py-1 text-xs tabular-nums"
                            />
                            <Button
                              type="submit"
                              size="icon"
                              aria-label="Confirmar preço-alvo"
                              className="h-8 w-8"
                              disabled={updateMutation.isPending}
                            >
                              <Check className="h-3.5 w-3.5" aria-hidden="true" />
                            </Button>
                            <Button
                              type="button"
                              variant="outline"
                              size="icon"
                              aria-label="Cancelar edição"
                              className="h-8 w-8"
                              onClick={() => setEditingId(null)}
                            >
                              <X className="h-3.5 w-3.5" aria-hidden="true" />
                            </Button>
                          </form>
                        ) : (
                          <button
                            type="button"
                            onClick={() => startEditTarget(item)}
                            className="tabular-nums mt-0.5 inline-flex cursor-pointer items-center gap-1 text-lg font-bold text-primary hover:underline"
                          >
                            <span>{formatCurrencyCents(item.target_price_cents)}</span>
                            <Pencil className="h-3.5 w-3.5" aria-hidden="true" />
                          </button>
                        )}
                      </div>
                    </div>
                  </div>

                  <div className="flex flex-col gap-3 border-t border-border pt-3 sm:flex-row sm:items-center sm:justify-between">
                    <div className="flex flex-wrap items-center gap-4 text-xs">
                      <label className="inline-flex cursor-pointer items-center gap-2">
                        <input
                          type="checkbox"
                          checked={item.notify_all_time_low}
                          onChange={(event) =>
                            updateMutation.mutate({
                              id: item.id,
                              notify_all_time_low: event.target.checked,
                            })
                          }
                          className="h-4 w-4 accent-[#ff4f00]"
                        />
                        <span>Alertar em mínima histórica</span>
                      </label>

                      <label className="inline-flex cursor-pointer items-center gap-2">
                        <input
                          type="checkbox"
                          checked={item.is_active}
                          onChange={(event) =>
                            updateMutation.mutate({
                              id: item.id,
                              is_active: event.target.checked,
                            })
                          }
                          className="h-4 w-4 accent-[#ff4f00]"
                        />
                        <span>Monitoramento ativo</span>
                      </label>
                    </div>

                    <div className="flex flex-wrap items-center gap-2">
                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        disabled={refreshMutation.isPending}
                        onClick={() => refreshMutation.mutate(item.id)}
                      >
                        <RefreshCw
                          className={`h-3.5 w-3.5 ${isRefreshingThis ? "animate-spin" : ""}`}
                          aria-hidden="true"
                        />
                        <span>{isRefreshingThis ? "Atualizando..." : "Atualizar agora"}</span>
                      </Button>

                      <Button
                        type="button"
                        variant="ghost"
                        size="sm"
                        disabled={deleteMutation.isPending}
                        onClick={() => deleteMutation.mutate(item.id)}
                        className="text-destructive hover:text-destructive"
                      >
                        <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                        <span>Remover</span>
                      </Button>
                    </div>
                  </div>
                </li>
              );
            })}
          </ul>
        )}
      </section>

      {/* Notification logs */}
      <section className="space-y-4 border-t border-border pt-6">
        <div className="flex items-center justify-between gap-3">
          <h2 id={notificationsHeadingId} className="text-sm font-semibold uppercase tracking-wide text-muted-foreground">
            Histórico de notificações ({notifications.length})
          </h2>
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() => notificationsQuery.refetch()}
            disabled={notificationsQuery.isFetching}
          >
            <RefreshCw
              className={`h-3.5 w-3.5 ${notificationsQuery.isFetching ? "animate-spin" : ""}`}
              aria-hidden="true"
            />
            <span>Recarregar</span>
          </Button>
        </div>

        {notificationsQuery.isError ? (
          <StatusBanner tone="error">{(notificationsQuery.error as Error).message}</StatusBanner>
        ) : notificationsQuery.isLoading ? (
          <div className="h-36 animate-pulse bg-secondary" />
        ) : notifications.length === 0 ? (
          <div className="rounded-sm border border-border bg-secondary p-6 text-sm text-muted-foreground">
            Nenhuma notificação registrada ainda. Use o botão &ldquo;Testar alerta (E-mail +
            ntfy)&rdquo; acima para validar o fluxo RabbitMQ.
          </div>
        ) : (
          <div
            tabIndex={0}
            role="region"
            aria-labelledby={notificationsHeadingId}
            className="table-wrapper"
          >
            <table className="data-table">
              <caption className="sr-only">Log de alertas enviados por e-mail e ntfy</caption>
              <thead>
                <tr>
                  <th scope="col">Data / Hora</th>
                  <th scope="col">Canal</th>
                  <th scope="col">Evento</th>
                  <th scope="col">Preço</th>
                  <th scope="col">Status</th>
                </tr>
              </thead>
              <tbody>
                {notifications.map((log) => (
                  <tr key={log.id}>
                    <th scope="row" className="tabular-nums whitespace-nowrap font-medium">
                      {formatDateTime(log.sent_at)}
                    </th>
                    <td data-label="Canal">{formatChannel(log.channel)}</td>
                    <td data-label="Evento">{formatEventType(log.event_type)}</td>
                    <td data-label="Preço" className="tabular-nums font-semibold">
                      {formatCurrencyCents(log.price_cents)}
                    </td>
                    <td data-label="Status">
                      <div className="space-y-1">
                        <Badge variant={log.status === "sent" ? "success" : "destructive"}>
                          {log.status === "sent" ? "Enviado" : log.status === "failed" ? "Falhou" : log.status}
                        </Badge>
                        {log.error_message ? (
                          <p className="text-xs text-destructive">{log.error_message}</p>
                        ) : null}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
