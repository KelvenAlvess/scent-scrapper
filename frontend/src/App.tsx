import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { BrowserRouter, Route, Routes } from "react-router";

import { AppShell } from "@/components/layout/AppShell";
import { HomePage } from "@/pages/HomePage";
import { PlaceholderPage } from "@/pages/PlaceholderPage";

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
            <Route path="/" element={<HomePage />} />
            <Route
              path="/watchlist"
              element={
                <PlaceholderPage
                  title="Watchlist & Alertas"
                  stage="Etapa 4 / Etapa 6"
                  description="Gerenciamento de perfumes monitorados, preço-alvo e histórico de alertas via RabbitMQ (e-mail + ntfy)."
                />
              }
            />
            <Route
              path="/recommendations"
              element={
                <PlaceholderPage
                  title="Coleção & Recomendações"
                  stage="Etapa 5 / Etapa 6"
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
