import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { BrowserRouter, Route, Routes } from "react-router";

import { AppShell } from "@/components/layout/AppShell";
import { PerfumeDetailPage } from "@/pages/PerfumeDetailPage";
import { PlaceholderPage } from "@/pages/PlaceholderPage";
import { SearchPage } from "@/pages/SearchPage";

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 30_000,
      refetchOnWindowFocus: false,
    },
  },
});

export function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <AppShell>
          <Routes>
            <Route path="/" element={<SearchPage />} />
            <Route path="/perfumes/:id" element={<PerfumeDetailPage />} />
            <Route
              path="/watchlist"
              element={
                <PlaceholderPage
                  title="Watchlist & Alertas"
                  stage="Etapa 6"
                  description="Gerenciamento de perfumes monitorados, preço-alvo e histórico de alertas via RabbitMQ (e-mail + ntfy)."
                />
              }
            />
            <Route
              path="/recommendations"
              element={
                <PlaceholderPage
                  title="Coleção & Recomendações"
                  stage="Etapa 6"
                  description="Busca semântica em linguagem natural, perfil olfativo pessoal via pgvector e re-ranking por oportunidade de preço."
                />
              }
            />
          </Routes>
        </AppShell>
      </BrowserRouter>
    </QueryClientProvider>
  );
}
