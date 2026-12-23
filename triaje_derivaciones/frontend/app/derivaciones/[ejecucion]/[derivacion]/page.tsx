"use client";
// Detalle de una derivación: la decisión con su evidencia y el formulario de revisión humana.
import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";

import { DetalleDeDerivacion } from "@/componentes/DetalleDeDerivacion";
import { FormularioDeRevision } from "@/componentes/FormularioDeRevision";
import { api, type Detalle } from "@/lib/api";

export default function PaginaDetalle() {
  const { ejecucion: ejecucionId, derivacion: derivacionId } = useParams<{ ejecucion: string; derivacion: string }>();
  const [detalle, setDetalle] = useState<Detalle | null>(null);
  const [error, setError] = useState<string | null>(null);

  const cargar = useCallback(() => {
    api.verDetalle(ejecucionId, derivacionId)
      .then(setDetalle)
      .catch((falla) => setError(falla instanceof Error ? falla.message : String(falla)));
  }, [ejecucionId, derivacionId]);

  useEffect(cargar, [cargar]);

  return (
    <>
      <p><Link href={`/?ejecucion=${ejecucionId}`}>← Volver a la bandeja</Link></p>
      <h1>Derivación {derivacionId}</h1>
      {error && <p className="error">{error}</p>}
      {detalle && (
        <div className="columnas">
          <DetalleDeDerivacion detalle={detalle} />
          <FormularioDeRevision ejecucionId={ejecucionId} detalle={detalle} alGuardar={cargar} />
        </div>
      )}
    </>
  );
}
