const brlFormatter = new Intl.NumberFormat("pt-BR", {
  style: "currency",
  currency: "BRL",
});

const dateShortFormatter = new Intl.DateTimeFormat("pt-BR", {
  day: "2-digit",
  month: "2-digit",
});

const dateFullFormatter = new Intl.DateTimeFormat("pt-BR", {
  day: "2-digit",
  month: "2-digit",
  year: "numeric",
});

const dateTimeFormatter = new Intl.DateTimeFormat("pt-BR", {
  day: "2-digit",
  month: "2-digit",
  year: "numeric",
  hour: "2-digit",
  minute: "2-digit",
});

export function formatCurrencyCents(cents: number | null | undefined): string {
  if (cents === null || cents === undefined) return "—";
  return brlFormatter.format(cents / 100);
}

export function formatCentsToInput(cents: number | null | undefined): string {
  if (cents === null || cents === undefined) return "";
  return (cents / 100).toFixed(2).replace(".", ",");
}

export function parseReaisToCents(raw: string): number | null {
  const cleaned = raw.trim().replace(/\s/g, "").replace(/^R\$\s*/i, "");
  if (!cleaned) return null;

  let normalized = cleaned;
  if (cleaned.includes(",") && cleaned.includes(".")) {
    normalized = cleaned.replace(/\./g, "").replace(",", ".");
  } else if (cleaned.includes(",")) {
    normalized = cleaned.replace(",", ".");
  }

  const parsed = Number(normalized);
  if (!Number.isFinite(parsed) || parsed <= 0) return null;
  return Math.round(parsed * 100);
}

export function formatDateShort(iso: string | Date): string {
  const date = typeof iso === "string" ? new Date(iso) : iso;
  return Number.isNaN(date.getTime()) ? "—" : dateShortFormatter.format(date);
}

export function formatDateFull(iso: string | Date): string {
  const date = typeof iso === "string" ? new Date(iso) : iso;
  return Number.isNaN(date.getTime()) ? "—" : dateFullFormatter.format(date);
}

export function formatDateTime(iso: string | Date | null | undefined): string {
  if (!iso) return "—";
  const date = typeof iso === "string" ? new Date(iso) : iso;
  return Number.isNaN(date.getTime()) ? "—" : dateTimeFormatter.format(date);
}

export function formatPercentDelta(deltaPct: number | null | undefined): string {
  if (deltaPct === null || deltaPct === undefined || !Number.isFinite(deltaPct)) return "—";
  const sign = deltaPct > 0 ? "+" : "";
  return `${sign}${deltaPct.toFixed(1).replace(".", ",")}%`;
}

export function formatPackagingType(value: string): string {
  switch (value) {
    case "regular":
      return "Regular";
    case "tester":
      return "Tester";
    case "decant":
      return "Decant";
    case "refill":
      return "Refil";
    case "coffret":
      return "Coffret";
    default:
      return value;
  }
}

export function formatGender(value: string | null | undefined): string {
  switch (value?.toLowerCase()) {
    case "masculine":
      return "Masculino";
    case "feminine":
      return "Feminino";
    case "unisex":
      return "Unissex";
    default:
      return value || "—";
  }
}

export function formatRelationType(value: string): string {
  switch (value) {
    case "inspired_by":
      return "Inspirado em / Contratipo";
    case "flanker_of":
      return "Flanker de";
    case "similar_to":
      return "Similar a";
    default:
      return value;
  }
}

export function formatCollectionStatus(value: string): string {
  switch (value) {
    case "owned":
      return "Na coleção";
    case "tested":
      return "Testado";
    case "wishlist":
      return "Lista de desejos";
    case "disliked":
      return "Não gostei";
    default:
      return value;
  }
}

export function formatEventType(value: string): string {
  switch (value) {
    case "price.target_reached":
      return "Preço-alvo atingido";
    case "price.all_time_low":
      return "Mínima histórica";
    case "price.test":
      return "Alerta de teste";
    default:
      return value;
  }
}

export function formatChannel(value: string): string {
  switch (value) {
    case "email":
      return "E-mail";
    case "ntfy":
      return "ntfy (push)";
    default:
      return value;
  }
}

export const STORE_COLORS: Record<string, string> = {
  mercadolivre: "#ca8a04",
  "amazon-br": "#0369a1",
  natura: "#ea580c",
  oboticario: "#15803d",
  granado: "#7e22ce",
  nuancielo: "#be123c",
  inthebox: "#111827",
};

const FALLBACK_SERIES_COLORS = [
  "#0369a1",
  "#15803d",
  "#7e22ce",
  "#ca8a04",
  "#be123c",
  "#0f766e",
  "#374151",
];

export function getStoreColor(slug: string, index = 0): string {
  return STORE_COLORS[slug] ?? FALLBACK_SERIES_COLORS[index % FALLBACK_SERIES_COLORS.length];
}
