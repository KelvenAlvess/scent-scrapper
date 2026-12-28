import { useQuery } from "@tanstack/react-query";
import { Activity, RefreshCw, TrendingDown } from "lucide-react";
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { apiClient } from "@/api/client";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";

const CHART_PREVIEW_POINTS = [
  { etapa: "Etapa 1", status: 100 },
  { etapa: "Etapa 2", status: 0 },
  { etapa: "Etapa 3", status: 0 },
  { etapa: "Etapa 4", status: 0 },
  { etapa: "Etapa 5", status: 0 },
  { etapa: "Etapa 6", status: 0 },
];

export function HomePage() {
  const healthQuery = useQuery({
    queryKey: ["api-health"],
    queryFn: async () => {
      const { data, error } = await apiClient.GET("/api/health");
      if (error || !data) {
        throw new Error("Não foi possível consultar /api/health");
      }
      return data;
    },
    retry: 1,
  });

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div className="space-y-1">
          <h1 className="text-2xl font-semibold tracking-tight sm:text-3xl">
            Painel de Inicialização
          </h1>
          <p className="text-sm text-muted-foreground">
            Monorepo configurado com React, Vite, Tailwind CSS v4, shadcn/ui, Recharts e cliente
            OpenAPI tipado conectado ao FastAPI.
          </p>
        </div>
        <Button
          type="button"
          variant="outline"
          size="sm"
          onClick={() => healthQuery.refetch()}
          disabled={healthQuery.isFetching}
        >
          <RefreshCw
            className={`h-4 w-4 ${healthQuery.isFetching ? "animate-spin" : ""}`}
            aria-hidden="true"
          />
          <span>Atualizar status</span>
        </Button>
      </div>

      <div className="grid gap-4 md:grid-cols-2">
        <Card>
          <CardHeader>
            <div className="flex items-center justify-between gap-2">
              <CardTitle className="flex items-center gap-2">
                <Activity className="h-4 w-4 text-primary" aria-hidden="true" />
                <span>Status da API (FastAPI)</span>
              </CardTitle>
              {healthQuery.isSuccess ? (
                <Badge variant="success">Conectado</Badge>
              ) : healthQuery.isError ? (
                <Badge variant="destructive">Indisponível</Badge>
              ) : (
                <Badge variant="secondary">Verificando...</Badge>
              )}
            </div>
            <CardDescription>
              Telemetria em tempo real via proxy <code>/api/health</code> com tipos gerados do
              OpenAPI.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-2 text-sm">
            {healthQuery.isSuccess ? (
              <dl className="grid grid-cols-2 gap-y-2">
                <dt className="text-muted-foreground">Aplicação</dt>
                <dd className="font-medium">{healthQuery.data.app}</dd>
                <dt className="text-muted-foreground">Versão</dt>
                <dd className="font-mono text-xs">{healthQuery.data.version}</dd>
                <dt className="text-muted-foreground">Ambiente</dt>
                <dd className="font-medium">{healthQuery.data.environment}</dd>
                <dt className="text-muted-foreground">Última checagem</dt>
                <dd className="font-mono text-xs">
                  {new Date(healthQuery.data.timestamp).toLocaleString("pt-BR")}
                </dd>
              </dl>
            ) : healthQuery.isError ? (
              <p className="text-sm text-destructive" role="alert">
                Backend offline. Execute <code>uv run uvicorn app.main:app --reload</code> em{" "}
                <code>backend/</code> para conectar.
              </p>
            ) : (
              <p className="text-sm text-muted-foreground">Consultando backend...</p>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <TrendingDown className="h-4 w-4 text-primary" aria-hidden="true" />
              <span>Motor de Gráficos (Recharts)</span>
            </CardTitle>
            <CardDescription>
              Validação da biblioteca que renderizará as séries históricas de preços por loja na
              Etapa 6.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <div className="h-44 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={CHART_PREVIEW_POINTS} margin={{ top: 8, right: 12, left: -16, bottom: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="var(--border)" />
                  <XAxis dataKey="etapa" tick={{ fontSize: 11 }} />
                  <YAxis domain={[0, 100]} unit="%" tick={{ fontSize: 11 }} />
                  <Tooltip />
                  <Line
                    type="monotone"
                    dataKey="status"
                    name="Conclusão"
                    stroke="var(--primary)"
                    strokeWidth={2}
                    dot={{ r: 3 }}
                  />
                </LineChart>
              </ResponsiveContainer>
            </div>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
