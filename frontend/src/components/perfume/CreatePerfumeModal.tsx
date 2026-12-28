import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useEffect, useId, useState, type FormEvent } from "react";

import { apiClient } from "@/api/client";
import { extractApiError, type BrandRead } from "@/api/helpers";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select } from "@/components/ui/select";
import { StatusBanner } from "@/components/ui/status-banner";

interface CreatePerfumeModalProps {
  open: boolean;
  onClose: () => void;
  brands: BrandRead[];
  initialName?: string;
  onCreated: (perfumeId: string) => void;
}

const CONCENTRATIONS = ["EDP", "EDT", "Parfum", "Extrait", "Deo Colônia", "Colônia"];

function parseCommaList(raw: string): string[] {
  return raw
    .split(",")
    .map((item) => item.trim())
    .filter(Boolean);
}

export function CreatePerfumeModal({
  open,
  onClose,
  brands,
  initialName = "",
  onCreated,
}: CreatePerfumeModalProps) {
  const queryClient = useQueryClient();

  const [brandName, setBrandName] = useState("");
  const [brandCountry, setBrandCountry] = useState("");
  const [name, setName] = useState("");
  const [concentration, setConcentration] = useState("EDP");
  const [gender, setGender] = useState("masculine");
  const [releaseYear, setReleaseYear] = useState("");
  const [volumeMl, setVolumeMl] = useState("100");
  const [accords, setAccords] = useState("");
  const [topNotes, setTopNotes] = useState("");
  const [heartNotes, setHeartNotes] = useState("");
  const [baseNotes, setBaseNotes] = useState("");
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const brandId = useId();
  const brandListId = useId();
  const countryId = useId();
  const nameId = useId();
  const concId = useId();
  const genderId = useId();
  const yearId = useId();
  const volId = useId();
  const accordsId = useId();
  const topId = useId();
  const heartId = useId();
  const baseId = useId();

  useEffect(() => {
    if (!open) return;
    setName(initialName.trim());
    setErrorMessage(null);
  }, [open, initialName]);

  const mutation = useMutation({
    mutationFn: async () => {
      const cleanBrand = brandName.trim();
      const cleanName = name.trim();
      if (!cleanBrand || !cleanName) {
        throw new Error("Informe a marca e o nome do perfume.");
      }

      const parsedYear = releaseYear.trim() ? Number.parseInt(releaseYear.trim(), 10) : null;
      if (
        releaseYear.trim() &&
        (parsedYear === null || !Number.isInteger(parsedYear) || parsedYear < 1700 || parsedYear > 2100)
      ) {
        throw new Error("Ano de lançamento inválido (1700–2100).");
      }

      const parsedVol = volumeMl.trim() ? Number.parseInt(volumeMl.trim(), 10) : null;
      if (
        volumeMl.trim() &&
        (parsedVol === null || !Number.isInteger(parsedVol) || parsedVol < 1 || parsedVol > 2000)
      ) {
        throw new Error("Volume inicial inválido (1–2000 ml).");
      }

      const { data, error } = await apiClient.POST("/api/perfumes", {
        body: {
          brand_name: cleanBrand,
          brand_country: brandCountry.trim() || null,
          name: cleanName,
          concentration: concentration || null,
          gender: gender || null,
          release_year: parsedYear,
          accords: parseCommaList(accords),
          notes: {
            top: parseCommaList(topNotes),
            heart: parseCommaList(heartNotes),
            base: parseCommaList(baseNotes),
          },
          variants: parsedVol ? [{ volume_ml: parsedVol, packaging_type: "regular" }] : [],
        },
      });
      if (error || !data) {
        throw new Error(extractApiError(error, "Não foi possível cadastrar o perfume."));
      }
      return data;
    },
    onSuccess: (created) => {
      queryClient.invalidateQueries({ queryKey: ["perfumes-search"] });
      queryClient.invalidateQueries({ queryKey: ["brands"] });
      setBrandName("");
      setBrandCountry("");
      setName("");
      setReleaseYear("");
      setVolumeMl("100");
      setAccords("");
      setTopNotes("");
      setHeartNotes("");
      setBaseNotes("");
      setErrorMessage(null);
      onClose();
      onCreated(created.id);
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
      title="Cadastrar perfume"
      description="Adicione manualmente um perfume que ainda não está no catálogo local."
      className="w-[min(94vw,40rem)]"
    >
      <form onSubmit={handleSubmit} className="space-y-4">
        {errorMessage ? <StatusBanner tone="error">{errorMessage}</StatusBanner> : null}

        <div className="grid gap-3 sm:grid-cols-2">
          <div className="space-y-1.5">
            <Label htmlFor={brandId}>
              Marca <span aria-hidden="true">*</span>
            </Label>
            <Input
              id={brandId}
              list={brandListId}
              required
              autoFocus
              placeholder="Ex.: O Boticário"
              value={brandName}
              onChange={(event) => setBrandName(event.target.value)}
            />
            <datalist id={brandListId}>
              {brands.map((brand) => (
                <option key={brand.id} value={brand.name} />
              ))}
            </datalist>
          </div>

          <div className="space-y-1.5">
            <Label htmlFor={countryId}>País (opcional)</Label>
            <Input
              id={countryId}
              placeholder="Ex.: Brazil"
              value={brandCountry}
              onChange={(event) => setBrandCountry(event.target.value)}
            />
          </div>
        </div>

        <div className="space-y-1.5">
          <Label htmlFor={nameId}>
            Nome do perfume <span aria-hidden="true">*</span>
          </Label>
          <Input
            id={nameId}
            required
            placeholder="Ex.: The Blend Bourbon"
            value={name}
            onChange={(event) => setName(event.target.value)}
          />
        </div>

        <div className="grid gap-3 sm:grid-cols-4">
          <div className="space-y-1.5">
            <Label htmlFor={concId}>Concentração</Label>
            <Select
              id={concId}
              value={concentration}
              onChange={(event) => setConcentration(event.target.value)}
            >
              {CONCENTRATIONS.map((conc) => (
                <option key={conc} value={conc}>
                  {conc}
                </option>
              ))}
            </Select>
          </div>

          <div className="space-y-1.5">
            <Label htmlFor={genderId}>Gênero</Label>
            <Select
              id={genderId}
              value={gender}
              onChange={(event) => setGender(event.target.value)}
            >
              <option value="masculine">Masculino</option>
              <option value="feminine">Feminino</option>
              <option value="unisex">Unissex</option>
            </Select>
          </div>

          <div className="space-y-1.5">
            <Label htmlFor={yearId}>Ano</Label>
            <Input
              id={yearId}
              type="text"
              inputMode="numeric"
              pattern="[0-9]*"
              placeholder="2019"
              value={releaseYear}
              onChange={(event) => setReleaseYear(event.target.value)}
            />
          </div>

          <div className="space-y-1.5">
            <Label htmlFor={volId}>Volume (ml)</Label>
            <Input
              id={volId}
              type="text"
              inputMode="numeric"
              pattern="[0-9]*"
              placeholder="100"
              value={volumeMl}
              onChange={(event) => setVolumeMl(event.target.value)}
            />
          </div>
        </div>

        <div className="space-y-1.5">
          <Label htmlFor={accordsId}>Acordes (separados por vírgula, opcional)</Label>
          <Input
            id={accordsId}
            placeholder="Ex.: warm spicy, vanilla, woody, amber"
            value={accords}
            onChange={(event) => setAccords(event.target.value)}
          />
        </div>

        <div className="grid gap-3 sm:grid-cols-3">
          <div className="space-y-1.5">
            <Label htmlFor={topId}>Notas de topo</Label>
            <Input
              id={topId}
              placeholder="Bergamota, Pimenta"
              value={topNotes}
              onChange={(event) => setTopNotes(event.target.value)}
            />
          </div>

          <div className="space-y-1.5">
            <Label htmlFor={heartId}>Notas de coração</Label>
            <Input
              id={heartId}
              placeholder="Canela, Cravo"
              value={heartNotes}
              onChange={(event) => setHeartNotes(event.target.value)}
            />
          </div>

          <div className="space-y-1.5">
            <Label htmlFor={baseId}>Notas de fundo</Label>
            <Input
              id={baseId}
              placeholder="Baunilha, Âmbar"
              value={baseNotes}
              onChange={(event) => setBaseNotes(event.target.value)}
            />
          </div>
        </div>

        <div className="flex items-center justify-end gap-2 border-t border-border pt-4">
          <Button type="button" variant="outline" onClick={onClose}>
            Cancelar
          </Button>
          <Button type="submit" disabled={mutation.isPending}>
            {mutation.isPending ? "Cadastrando..." : "Salvar perfume"}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
