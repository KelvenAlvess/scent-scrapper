import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { BrowserRouter, Route, Routes } from "react-router";

import { AppShell } from "@/components/layout/AppShell";
import { PerfumeDetailPage } from "@/pages/PerfumeDetailPage";
import { RecommendationsPage } from "@/pages/RecommendationsPage";
import { SearchPage } from "@/pages/SearchPage";
import { WatchlistPage } from "@/pages/WatchlistPage";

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
            <Route path="/watchlist" element={<WatchlistPage />} />
            <Route path="/recommendations" element={<RecommendationsPage />} />
          </Routes>
        </AppShell>
      </BrowserRouter>
    </QueryClientProvider>
  );
}
