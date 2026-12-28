import { useQuery } from "@tanstack/react-query";
import { Bell, BellPlus, TrendingDown } from "lucide-react";
import { useMemo, useState } from "react";
import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { apiClient } from "@/api/client";
import {
  extractApiError,
  type HistoryRange,
  type WatchlistItemRead,
} from "@/api/helpers";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { StatusBanner } from "@/components/ui/status-banner";
import {
  formatCurrencyCents,
  formatDateShort,
  formatDateTime,
  formatPercentDelta,
  getStoreColor,
} from "@/lib/format";

interface PriceHistoryChartProps {
  variantId: string;
  watchlistItem: WatchlistItemRead | undefined;
  onOpenWatchlist: () => void;
  onTriggerLiveSearch: () => void;
  onOpenManualLink: () => void;
}

const RANGE_OPTIONS: Array<{ value: HistoryRange; label: string }> = [
  { value: "30d", label: "30d" },
  { value: "90d", label: "90d" },
  { value: "1y", label: "1a" },
  { value: "all", label: "Tudo" },
];

interface ChartRow {
  timestamp: number;
  label: string;
  [key: string]: number | string | boolean | null | undefined;
}

interface CustomTooltipPayloadItem {
  dataKey?: string | number;
  name?: string;
  value?: number;
  color?: string;
  payload?: ChartRow;
}

interface CustomTooltipProps {
  active?: boolean;
  payload?: CustomTooltipPayloadItem[];
}

function PriceChartTooltip({ active, payload }: CustomTooltipProps) {
  if (!active || !payload || payload.length === 0) return null;
  const row = payload[0]?.payload;
  if (!row) return null;

  return (
    <div className="min-w-52 rounded-sm border border-foreground bg-card p-3 text-xs">
      <p className="tabular-nums mb-2 border-b border-border pb-1.5 font-semibold text-foreground">
        {formatDateTime(new Date(row.timestamp))}
      </p>
      <ul className="space-y-1.5">
        {payload.map((entry) => {
          const key = String(entry.dataKey ?? "");
          const cashCents = typeof entry.value === "number" ? entry.value : null;
          const instCents = row[`${key}__inst`];
          const maxInst = row[`${key}__maxInst`];
          const inStock = row[`${key}__stock`];
          return (
            <li key={key} className="space-y-0.5">
              <div className="flex items-center justify-between gap-3">
                <span className="flex items-center gap-1.5 font-medium text-foreground">
                  <span
                    className="inline-block h-2 w-2 rounded-full"
                    style={{ backgroundColor: entry.color || "#111111" }}
                    aria-hidden="true"
                  />
                  {entry.name}
                </span>
                <span className="tabular-nums font-bold text-foreground">
                  {formatCurrencyCents(cashCents)}
                </span>
              </div>
              <div className="flex items-center justify-between gap-2 pl-3.5 text-[11px] text-muted-foreground">
                <span className="tabular-nums">
                  {typeof instCents === "number"
                    ? maxInst
                      ? `Parcelado: ${formatCurrencyCents(instCents)} (${maxInst}x)`
                      : `Parcelado: ${formatCurrencyCents(instCents)}`
                    : "À vista (PIX/boleto)"}
                </span>
                {inStock === false ? <span className="text-red-700">Esgotado</span> : null}
              </div>
            </li>
          );
        })}
      </ul>
    </div>
  );
}

export function PriceHistoryChart({
  variantId,
  watchlistItem,
  onOpenWatchlist,
  onTriggerLiveSearch,
  onOpenManualLink,
}: PriceHistoryChartProps) {
  const [range, setRange] = useState<HistoryRange>("90d");

  const historyQuery = useQuery({
    queryKey: ["price-history", variantId, range],
    queryFn: async () => {
      const { data, error } = await apiClient.GET("/api/variants/{variant_id}/price-history", {
        params: {
          path: { variant_id: variantId },
          query: { range },
        },
      });
      if (error || !data) {
        throw new Error(extractApiError(error, "Não foi possível carregar o histórico de preços."));
      }
      return data;
    },
  });

  const { chartData, seriesMeta, latestTableRows, yDomain } = useMemo(() => {
    const data = historyQuery.data;
    const seriesList = data?.series ?? [];
    if (!data || seriesList.length === 0) {
      return {
        chartData: [] as ChartRow[],
        seriesMeta: [] as Array<{ key: string; name: string; color: string }>,
        latestTableRows: [] as Array<{
          key: string;
          capturedAt: string;
          storeName: string;
          priceCashCents: number;
          priceInstallmentCents: number | null;
          maxInstallments: number | null;
          inStock: boolean;
        }>,
        yDomain: ["auto", "auto"] as [number | "auto", number | "auto"],
      };
    }

    const rowMap = new Map<number, ChartRow>();
    const meta: Array<{ key: string; name: string; color: string }> = [];
    const flatRows: Array<{
      key: string;
      capturedAt: string;
      storeName: string;
      priceCashCents: number;
      priceInstallmentCents: number | null;
      maxInstallments: number | null;
      inStock: boolean;
    }> = [];

    let minCents = Number.POSITIVE_INFINITY;
    let maxCents = Number.NEGATIVE_INFINITY;

    seriesList.forEach((serie, index) => {
      const key = `s_${serie.store_listing_id}`;
      const sameSlugCount = seriesList.filter((item) => item.store_slug === serie.store_slug).length;
      const displayName = sameSlugCount > 1 ? `${serie.store_name} #${index + 1}` : serie.store_name;
      meta.push({
        key,
        name: displayName,
        color: getStoreColor(serie.store_slug, index),
      });

      for (const point of serie.points ?? []) {
        const ts = new Date(point.captured_at).getTime();
        if (Number.isNaN(ts)) continue;
        const existing = rowMap.get(ts) ?? {
          timestamp: ts,
          label: formatDateShort(point.captured_at),
        };
        existing[key] = point.price_cash_cents;
        existing[`${key}__inst`] = point.price_installment_cents ?? null;
        existing[`${key}__maxInst`] = point.max_installments ?? null;
        existing[`${key}__stock`] = point.in_stock;
        rowMap.set(ts, existing);

        minCents = Math.min(minCents, point.price_cash_cents);
        maxCents = Math.max(maxCents, point.price_cash_cents);

        flatRows.push({
          key: `${key}-${point.captured_at}`,
          capturedAt: point.captured_at,
          storeName: displayName,
          priceCashCents: point.price_cash_cents,
          priceInstallmentCents: point.price_installment_cents ?? null,
          maxInstallments: point.max_installments ?? null,
          inStock: point.in_stock,
        });
      }
    });

    const targetCents = data.target_price_cents ?? watchlistItem?.target_price_cents ?? null;
    if (targetCents) {
      minCents = Math.min(minCents, targetCents);
      maxCents = Math.max(maxCents, targetCents);
    }

    const rows = Array.from(rowMap.values()).sort((a, b) => a.timestamp - b.timestamp);
    flatRows.sort((a, b) => new Date(b.capturedAt).getTime() - new Date(a.capturedAt).getTime());

    let computedDomain: [number | "auto", number | "auto"] = ["auto", "auto"];
    if (Number.isFinite(minCents) && Number.isFinite(maxCents)) {
      const pad = Math.max(2000, Math.round((maxCents - minCents) * 0.12));
      computedDomain = [Math.max(0, minCents - pad), maxCents + pad];
    }

    return {
      chartData: rows,
      seriesMeta: meta,
      latestTableRows: flatRows.slice(0, 20),
      yDomain: computedDomain,
    };
  }, [historyQuery.data, watchlistItem?.target_price_cents]);

  const stats = historyQuery.data?.stats;
  const targetPriceCents =
    historyQuery.data?.target_price_cents ?? watchlistItem?.target_price_cents ?? null;
  const snapshotsCount = stats?.snapshots_count ?? 0;

  return (
    <section className="space-y-4">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h2 className="text-lg font-bold tracking-tight">Histórico de Preços</h2>
          <p className="text-sm text-muted-foreground">
            Comparativo temporal à vista (PIX/boleto) entre as lojas vinculadas a esta variante.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="inline-flex rounded-sm border border-border bg-secondary p-0.5">
            {RANGE_OPTIONS.map((opt) => {
              const active = range === opt.value;
              return (
                <button
                  key={opt.value}
                  type="button"
                  aria-pressed={active}
                  onClick={() => setRange(opt.value)}
                  className={`min-h-8 cursor-pointer rounded-sm px-3 text-xs font-semibold transition-colors ${
                    active
                      ? "bg-card text-foreground border border-border"
                      : "text-muted-foreground hover:text-foreground border border-transparent"
                  }`}
                >
                  {opt.label}
                </button>
              );
            })}
          </div>

          <Button
            type="button"
            variant={watchlistItem ? "outline" : "default"}
            size="sm"
            onClick={onOpenWatchlist}
          >
            {watchlistItem ? (
              <>
                <Bell className="h-3.5 w-3.5 text-primary" aria-hidden="true" />
                <span>Editar Watchlist</span>
              </>
            ) : (
              <>
                <BellPlus className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Monitorar preço</span>
              </>
            )}
          </Button>
        </div>
      </div>

      {/* Swiss Index Ledger KPIs */}
      <div className="grid gap-px border border-border bg-border sm:grid-cols-2 lg:grid-cols-4">
        <div className="border-l-2 border-l-primary bg-card p-4">
          <p className="text-[11px] font-semibold uppercase tracking-wide text-muted-foreground">
            Melhor preço atual
          </p>
          <p className="tabular-nums mt-1 text-2xl font-bold tracking-tight">
            {formatCurrencyCents(stats?.current_best_price_cents)}
          </p>
          <div className="mt-1.5 flex min-h-5 items-center gap-1.5">
            {stats?.is_all_time_low ? (
              <Badge variant="success">
                <TrendingDown className="h-3 w-3" aria-hidden="true" />
                Mínima histórica
              </Badge>
            ) : (
              <span className="text-xs text-muted-foreground">
                {snapshotsCount} {snapshotsCount === 1 ? "coleta" : "coletas"} no período
              </span>
            )}
          </div>
        </div>

        <div className="bg-card p-4">
          <p className="text-[11px] font-semibold uppercase tracking-wide text-muted-foreground">
            Mínima histórica
          </p>
          <p className="tabular-nums mt-1 text-2xl font-bold tracking-tight">
            {formatCurrencyCents(stats?.all_time_low_cents)}
          </p>
          <p className="tabular-nums mt-1.5 text-xs text-muted-foreground">
            Máxima: {formatCurrencyCents(stats?.all_time_high_cents)}
          </p>
        </div>

        <div className="bg-card p-4">
          <p className="text-[11px] font-semibold uppercase tracking-wide text-muted-foreground">
            Média 90 dias
          </p>
          <p className="tabular-nums mt-1 text-2xl font-bold tracking-tight">
            {formatCurrencyCents(stats?.avg_90d_cents)}
          </p>
          <p
            className={`tabular-nums mt-1.5 text-xs font-medium ${
              (stats?.delta_vs_avg_90d_pct ?? 0) < 0
                ? "text-emerald-700"
                : (stats?.delta_vs_avg_90d_pct ?? 0) > 0
                  ? "text-red-700"
                  : "text-muted-foreground"
            }`}
          >
            {stats?.delta_vs_avg_90d_pct !== null && stats?.delta_vs_avg_90d_pct !== undefined
              ? `${formatPercentDelta(stats.delta_vs_avg_90d_pct)} vs. média`
              : "Sem base suficiente"}
          </p>
        </div>

        <div className="bg-card p-4">
          <p className="text-[11px] font-semibold uppercase tracking-wide text-muted-foreground">
            Preço-alvo
          </p>
          <p className="tabular-nums mt-1 text-2xl font-bold tracking-tight text-primary">
            {formatCurrencyCents(targetPriceCents)}
          </p>
          <p className="mt-1.5 text-xs text-muted-foreground">
            {watchlistItem
              ? watchlistItem.is_active
                ? "Alerta ativo (e-mail + ntfy)"
                : "Monitoramento pausado"
              : "Não monitorado"}
          </p>
        </div>
      </div>

      {historyQuery.isError ? (
        <StatusBanner tone="error">{(historyQuery.error as Error).message}</StatusBanner>
      ) : null}

      <figure className="rounded-sm border border-border bg-card p-4 sm:p-5">
        {historyQuery.isLoading ? (
          <div className="flex h-72 items-center justify-center text-sm text-muted-foreground">
            Carregando série histórica...
          </div>
        ) : snapshotsCount === 0 || chartData.length === 0 ? (
          <div className="flex min-h-64 flex-col items-center justify-center gap-3 text-center">
            <p className="text-base font-semibold">Nenhum snapshot de preço registrado ainda</p>
            <p className="max-w-md text-sm text-muted-foreground">
              Busque ofertas ao vivo nas lojas ou vincule uma URL manualmente para iniciar o
              histórico desta variante.
            </p>
            <div className="flex flex-wrap justify-center gap-2 pt-1">
              <Button type="button" size="sm" onClick={onTriggerLiveSearch}>
                Buscar ofertas ao vivo
              </Button>
              <Button type="button" variant="outline" size="sm" onClick={onOpenManualLink}>
                Vincular URL manual
              </Button>
            </div>
          </div>
        ) : (
          <div className="space-y-3">
            {snapshotsCount === 1 ? (
              <StatusBanner tone="info">
                Apenas 1 registro de preço coletado até agora. O ponto já aparece no gráfico e
                novas coletas automáticas ou manuais formarão a curva comparativa.
              </StatusBanner>
            ) : null}

            <div className="h-72 w-full sm:h-80">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={chartData} margin={{ top: 12, right: 16, left: 6, bottom: 8 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e2e6" />
                  <XAxis
                    dataKey="timestamp"
                    type="number"
                    scale="time"
                    domain={["dataMin", "dataMax"]}
                    tickFormatter={(value: number) => formatDateShort(new Date(value))}
                    tick={{ fontSize: 11, fill: "#52525b" }}
                  />
                  <YAxis
                    domain={yDomain}
                    tickFormatter={(cents: number) => `R$ ${Math.round(cents / 100)}`}
                    tick={{ fontSize: 11, fill: "#52525b" }}
                    width={72}
                  />
                  <Tooltip content={<PriceChartTooltip />} />
                  <Legend wrapperStyle={{ fontSize: 12, paddingTop: 8 }} />

                  {targetPriceCents ? (
                    <ReferenceLine
                      y={targetPriceCents}
                      stroke="#ff4f00"
                      strokeDasharray="6 4"
                      strokeWidth={1.5}
                      label={{
                        value: `Alvo ${formatCurrencyCents(targetPriceCents)}`,
                        position: "insideTopRight",
                        fill: "#ff4f00",
                        fontSize: 11,
                        fontWeight: 600,
                      }}
                    />
                  ) : null}

                  {seriesMeta.map((serie) => (
                    <Line
                      key={serie.key}
                      type="monotone"
                      dataKey={serie.key}
                      name={serie.name}
                      stroke={serie.color}
                      strokeWidth={2}
                      dot={{ r: 4 }}
                      activeDot={{ r: 6 }}
                      connectNulls
                    />
                  ))}
                </LineChart>
              </ResponsiveContainer>
            </div>
          </div>
        )}

        <figcaption className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-border pt-3 text-xs text-muted-foreground">
          <span>
            Período: {RANGE_OPTIONS.find((item) => item.value === range)?.label ?? range}. Valores
            à vista em reais (BRL).
          </span>
          {latestTableRows.length > 0 ? (
            <span>Últimos {latestTableRows.length} registros disponíveis na tabela abaixo.</span>
          ) : null}
        </figcaption>

        {latestTableRows.length > 0 ? (
          <details className="mt-3">
            <summary className="cursor-pointer text-xs font-semibold text-foreground hover:text-primary">
              Ver tabela de registros do gráfico (acessibilidade)
            </summary>
            <div
              tabIndex={0}
              role="region"
              aria-label="Registros históricos de preço"
              className="table-wrapper mt-3"
            >
              <table className="data-table">
                <caption className="sr-only">
                  Últimos registros de preço por loja para a variante selecionada
                </caption>
                <thead>
                  <tr>
                    <th scope="col">Data</th>
                    <th scope="col">Loja</th>
                    <th scope="col">À vista</th>
                    <th scope="col">Parcelado</th>
                    <th scope="col">Estoque</th>
                  </tr>
                </thead>
                <tbody>
                  {latestTableRows.map((row) => (
                    <tr key={row.key}>
                      <th scope="row" className="tabular-nums whitespace-nowrap font-medium">
                        {formatDateTime(row.capturedAt)}
                      </th>
                      <td data-label="Loja">{row.storeName}</td>
                      <td data-label="À vista" className="tabular-nums font-semibold">
                        {formatCurrencyCents(row.priceCashCents)}
                      </td>
                      <td data-label="Parcelado" className="tabular-nums">
                        {row.priceInstallmentCents
                          ? row.maxInstallments
                            ? `${formatCurrencyCents(row.priceInstallmentCents)} (${row.maxInstallments}x)`
                            : formatCurrencyCents(row.priceInstallmentCents)
                          : "—"}
                      </td>
                      <td data-label="Estoque">
                        {row.inStock ? "Em estoque" : "Esgotado"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </details>
        ) : null}
      </figure>
    </section>
  );
}
