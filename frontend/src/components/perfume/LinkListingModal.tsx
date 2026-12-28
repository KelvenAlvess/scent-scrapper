import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useId, useState, type FormEvent } from "react";

import { apiClient } from "@/api/client";
import { extractApiError, type StoreRead } from "@/api/helpers";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select } from "@/components/ui/select";
import { StatusBanner } from "@/components/ui/status-banner";
import { parseReaisToCents } from "@/lib/format";

interface LinkListingModalProps {
  open: boolean;
  onClose: () => void;
  perfumeId: string;
  variantId: string;
  stores: StoreRead[];
  onLinked: (message: string) => void;
}

export function LinkListingModal({
  open,
  onClose,
  perfumeId,
  variantId,
  stores,
  onLinked,
}: LinkListingModalProps) {
  const queryClient = useQueryClient();
  const [url, setUrl] = useState("");
  const [storeSlug, setStoreSlug] = useState("");
  const [rawTitle, setRawTitle] = useState("");
  const [priceCash, setPriceCash] = useState("");
  const [priceInstallment, setPriceInstallment] = useState("");
  const [maxInstallments, setMaxInstallments] = useState("");
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const urlId = useId();
  const storeId = useId();
  const titleId = useId();
  const cashId = useId();
  const instId = useId();
  const maxInstId = useId();

  const mutation = useMutation({
    mutationFn: async () => {
      const trimmedUrl = url.trim();
      if (!trimmedUrl) {
        throw new Error("Informe a URL do anúncio.");
      }

      const cashCents = priceCash.trim() ? parseReaisToCents(priceCash) : null;
      if (priceCash.trim() && cashCents === null) {
        throw new Error("Preço à vista inválido. Use o formato 499,90.");
      }

      const instCents = priceInstallment.trim() ? parseReaisToCents(priceInstallment) : null;
      if (priceInstallment.trim() && instCents === null) {
        throw new Error("Preço parcelado inválido. Use o formato 549,90.");
      }

      const maxInstNum = maxInstallments.trim()
        ? Number.parseInt(maxInstallments.trim(), 10)
        : null;
      if (
        maxInstallments.trim() &&
        (maxInstNum === null || !Number.isInteger(maxInstNum) || maxInstNum < 1 || maxInstNum > 36)
      ) {
        throw new Error("Número de parcelas deve estar entre 1 e 36.");
      }

      const { data, error } = await apiClient.POST("/api/listings", {
        body: {
          variant_id: variantId,
          url: trimmedUrl,
          store_slug: storeSlug || null,
          raw_title: rawTitle.trim() || null,
          price_cash_cents: cashCents,
          price_installment_cents: instCents,
          max_installments: maxInstNum,
          in_stock: true,
          match_confidence: 1.0,
          is_verified: true,
        },
      });
      if (error || !data) {
        throw new Error(extractApiError(error, "Não foi possível vincular o anúncio."));
      }
      return data;
    },
    onSuccess: (created) => {
      queryClient.invalidateQueries({ queryKey: ["perfume", perfumeId] });
      queryClient.invalidateQueries({ queryKey: ["price-history", variantId] });
      queryClient.invalidateQueries({ queryKey: ["watchlist"] });
      setUrl("");
      setStoreSlug("");
      setRawTitle("");
      setPriceCash("");
      setPriceInstallment("");
      setMaxInstallments("");
      setErrorMessage(null);
      onLinked(`Anúncio vinculado em ${created.store_name}.`);
      onClose();
    },
    onError: (err) => {
      setErrorMessage((err as Error).message);
    },
  });

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setErrorMessage(null);
    mutation.mutate();
  };

  return (
    <Dialog
      open={open}
      onClose={() => {
        setErrorMessage(null);
        onClose();
      }}
      title="Vincular URL manual"
      description="Informe a URL do anúncio. Se deixar preço e título em branco, o backend tenta coletar os dados automaticamente."
    >
      <form onSubmit={handleSubmit} className="space-y-4">
        {errorMessage ? <StatusBanner tone="error">{errorMessage}</StatusBanner> : null}

        <div className="space-y-1.5">
          <Label htmlFor={urlId}>
            URL do anúncio <span aria-hidden="true">*</span>
          </Label>
          <Input
            id={urlId}
            name="url"
            type="url"
            required
            autoFocus
            autoCorrect="off"
            autoCapitalize="none"
            spellCheck={false}
            placeholder="https://www.amazon.com.br/dp/..."
            value={url}
            onChange={(event) => {
              setUrl(event.target.value);
              setErrorMessage(null);
            }}
          />
        </div>

        <div className="grid gap-3 sm:grid-cols-2">
          <div className="space-y-1.5">
            <Label htmlFor={storeId}>Loja (opcional)</Label>
            <Select
              id={storeId}
              name="store_slug"
              value={storeSlug}
              onChange={(event) => setStoreSlug(event.target.value)}
            >
              <option value="">Detectar pela URL</option>
              {stores.map((store) => (
                <option key={store.id} value={store.slug}>
                  {store.name}
                </option>
              ))}
            </Select>
          </div>

          <div className="space-y-1.5">
            <Label htmlFor={titleId}>Título do anúncio (opcional)</Label>
            <Input
              id={titleId}
              name="raw_title"
              placeholder="Nome exibido na loja"
              value={rawTitle}
              onChange={(event) => setRawTitle(event.target.value)}
            />
          </div>
        </div>

        <div className="grid gap-3 sm:grid-cols-3">
          <div className="space-y-1.5">
            <Label htmlFor={cashId}>À vista (R$)</Label>
            <Input
              id={cashId}
              name="price_cash"
              type="text"
              inputMode="decimal"
              placeholder="499,90"
              value={priceCash}
              onChange={(event) => setPriceCash(event.target.value)}
            />
          </div>

          <div className="space-y-1.5">
            <Label htmlFor={instId}>Parcelado (R$)</Label>
            <Input
              id={instId}
              name="price_installment"
              type="text"
              inputMode="decimal"
              placeholder="549,90"
              value={priceInstallment}
              onChange={(event) => setPriceInstallment(event.target.value)}
            />
          </div>

          <div className="space-y-1.5">
            <Label htmlFor={maxInstId}>Máx. parcelas</Label>
            <Input
              id={maxInstId}
              name="max_installments"
              type="text"
              inputMode="numeric"
              pattern="[0-9]*"
              placeholder="10"
              value={maxInstallments}
              onChange={(event) => setMaxInstallments(event.target.value)}
            />
          </div>
        </div>

        <div className="flex items-center justify-end gap-2 border-t border-border pt-4">
          <Button type="button" variant="outline" onClick={onClose}>
            Cancelar
          </Button>
          <Button type="submit" disabled={mutation.isPending}>
            {mutation.isPending ? "Vinculando..." : "Salvar vínculo"}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
