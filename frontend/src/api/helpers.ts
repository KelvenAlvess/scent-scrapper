import type { components } from "./schema";

export type BrandRead = components["schemas"]["BrandRead"];
export type StoreRead = components["schemas"]["StoreRead"];
export type PerfumeSummaryRead = components["schemas"]["PerfumeSummaryRead"];
export type PerfumeDetailRead = components["schemas"]["PerfumeDetailRead"];
export type PerfumeVariantRead = components["schemas"]["PerfumeVariantRead"];
export type PerfumeRelationRead = components["schemas"]["PerfumeRelationRead"];
export type ListingOfferSummary = components["schemas"]["ListingOfferSummary"];
export type PerfumeSearchResponse = components["schemas"]["PerfumeSearchResponse"];

export type LiveOfferRead = components["schemas"]["LiveOfferRead"];
export type StoreSearchErrorRead = components["schemas"]["StoreSearchErrorRead"];
export type LiveSearchResponse = components["schemas"]["LiveSearchResponse"];
export type StoreListingCreate = components["schemas"]["StoreListingCreate"];
export type StoreListingRead = components["schemas"]["StoreListingRead"];

export type WatchlistItemRead = components["schemas"]["WatchlistItemRead"];
export type WatchlistCreate = components["schemas"]["WatchlistCreate"];
export type WatchlistUpdate = components["schemas"]["WatchlistUpdate"];
export type WatchlistRefreshResponse = components["schemas"]["WatchlistRefreshResponse"];
export type VariantPriceHistoryRead = components["schemas"]["VariantPriceHistoryRead"];
export type StorePriceSeriesRead = components["schemas"]["StorePriceSeriesRead"];
export type PricePointRead = components["schemas"]["PricePointRead"];
export type HistoryRange = "30d" | "90d" | "1y" | "all";

export type NotificationLogRead = components["schemas"]["NotificationLogRead"];
export type NotificationTestResponse = components["schemas"]["NotificationTestResponse"];

export type RecommendedPerfumeRead = components["schemas"]["RecommendedPerfumeRead"];
export type SimilarPerfumesResponse = components["schemas"]["SimilarPerfumesResponse"];
export type SemanticSearchResponse = components["schemas"]["SemanticSearchResponse"];
export type ForYouRecommendationsResponse = components["schemas"]["ForYouRecommendationsResponse"];
export type UserPerfumeRead = components["schemas"]["UserPerfumeRead"];
export type UserPerfumeUpsert = components["schemas"]["UserPerfumeUpsert"];
export type UserNotePreferenceRead = components["schemas"]["UserNotePreferenceRead"];
export type UserNotePreferenceUpsert = components["schemas"]["UserNotePreferenceUpsert"];
export type CollectionStatus = UserPerfumeUpsert["status"];
export type NotePreferenceType = UserNotePreferenceUpsert["preference"];

export function extractApiError(error: unknown, fallback: string): string {
  if (!error || typeof error !== "object") {
    if (error instanceof Error && error.message) return error.message;
    return fallback;
  }

  const record = error as { detail?: unknown; message?: unknown };
  if (typeof record.detail === "string" && record.detail.trim()) {
    return record.detail;
  }
  if (Array.isArray(record.detail) && record.detail.length > 0) {
    const messages = record.detail
      .map((item) => {
        if (typeof item === "string") return item;
        if (item && typeof item === "object" && "msg" in item) {
          const msg = String((item as { msg: unknown }).msg);
          const loc =
            "loc" in item && Array.isArray((item as { loc: unknown }).loc)
              ? (item as { loc: unknown[] }).loc.filter((part) => part !== "body").join(".")
              : "";
          return loc ? `${loc}: ${msg}` : msg;
        }
        return "";
      })
      .filter(Boolean);
    if (messages.length > 0) return messages.join(" | ");
  }
  if (typeof record.message === "string" && record.message.trim()) {
    return record.message;
  }
  return fallback;
}
