import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useEffect, useId, useState, type FormEvent } from "react";

import { apiClient } from "@/api/client";
import { extractApiError, type WatchlistItemRead } from "@/api/helpers";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { StatusBanner } from "@/components/ui/status-banner";
import { formatCentsToInput, parseReaisToCents } from "@/lib/format";

interface WatchlistModalProps {
  open: boolean;
  onClose: () => void;
  variantId: string;
  variantLabel: string;
  existingItem: WatchlistItemRead | undefined;
  onSaved: (message: string) => void;
}

export function WatchlistModal({
  open,
  onClose,
  variantId,
  variantLabel,
  existingItem,
  onSaved,
}: WatchlistModalProps) {
  const queryClient = useQueryClient();
  const [targetInput, setTargetInput] = useState("");
  const [notifyAllTimeLow, setNotifyAllTimeLow] = useState(true);
  const [isActive, setIsActive] = useState(true);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const targetId = useId();
  const atlId = useId();
  const activeId = useId();

  useEffect(() => {
    if (!open) return;
    setTargetInput(formatCentsToInput(existingItem?.target_price_cents));
    setNotifyAllTimeLow(existingItem?.notify_all_time_low ?? true);
    setIsActive(existingItem?.is_active ?? true);
    setErrorMessage(null);
  }, [open, existingItem]);

  const mutation = useMutation({
    mutationFn: async () => {
      const targetCents = targetInput.trim() ? parseReaisToCents(targetInput) : null;
      if (targetInput.trim() && targetCents === null) {
        throw new Error("Preço-alvo inválido. Informe um valor positivo como 399,90.");
      }

      if (existingItem) {
        const { data, error } = await apiClient.PATCH("/api/watchlist/{item_id}", {
          params: { path: { item_id: existingItem.id } },
          body: {
            target_price_cents: targetCents,
            notify_all_time_low: notifyAllTimeLow,
            is_active: isActive,
          },
        });
        if (error || !data) {
          throw new Error(extractApiError(error, "Erro ao atualizar Watchlist."));
        }
        return data;
      }

      const { data, error } = await apiClient.POST("/api/watchlist", {
        body: {
          variant_id: variantId,
          target_price_cents: targetCents,
          notify_all_time_low: notifyAllTimeLow,
          is_active: isActive,
        },
      });
      if (error || !data) {
        throw new Error(extractApiError(error, "Erro ao adicionar à Watchlist."));
      }
      return data;
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["watchlist"] });
      queryClient.invalidateQueries({ queryKey: ["price-history", variantId] });
      onSaved(existingItem ? "Alertas da Watchlist atualizados." : "Variante adicionada à Watchlist.");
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
      onClose={onClose}
      title={existingItem ? "Editar Watchlist" : "Adicionar à Watchlist"}
      description={`Configurar monitoramento automático para ${variantLabel}.`}
    >
      <form onSubmit={handleSubmit} className="space-y-4">
        {errorMessage ? <StatusBanner tone="error">{errorMessage}</StatusBanner> : null}

        <div className="space-y-1.5">
          <Label htmlFor={targetId}>Preço-alvo à vista (R$, opcional)</Label>
          <Input
            id={targetId}
            name="target_price"
            type="text"
            inputMode="decimal"
            autoFocus
            placeholder="Ex.: 399,90"
            value={targetInput}
            onChange={(event) => {
              setTargetInput(event.target.value);
              setErrorMessage(null);
            }}
          />
          <p className="text-xs text-muted-foreground">
            Você recebe alerta por e-mail e ntfy quando uma oferta atingir ou ficar abaixo desse
            valor.
          </p>
        </div>

        <div className="space-y-2.5 border-t border-border pt-3">
          <div className="flex items-start gap-2.5">
            <input
              id={atlId}
              type="checkbox"
              checked={notifyAllTimeLow}
              onChange={(event) => setNotifyAllTimeLow(event.target.checked)}
              className="mt-0.5 h-4 w-4 accent-[#ff4f00]"
            />
            <label htmlFor={atlId} className="text-sm text-foreground">
              Alertar quando atingir mínima histórica
            </label>
          </div>

          <div className="flex items-start gap-2.5">
            <input
              id={activeId}
              type="checkbox"
              checked={isActive}
              onChange={(event) => setIsActive(event.target.checked)}
              className="mt-0.5 h-4 w-4 accent-[#ff4f00]"
            />
            <label htmlFor={activeId} className="text-sm text-foreground">
              Monitoramento periódico ativo
            </label>
          </div>
        </div>

        <div className="flex items-center justify-end gap-2 border-t border-border pt-4">
          <Button type="button" variant="outline" onClick={onClose}>
            Cancelar
          </Button>
          <Button type="submit" disabled={mutation.isPending}>
            {mutation.isPending ? "Salvando..." : "Salvar"}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
