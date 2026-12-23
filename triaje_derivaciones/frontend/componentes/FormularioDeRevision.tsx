"use client";
// Una persona decide la urgencia y la especialidad finales. La decisión del sistema no se borra.
import { type FormEvent, useState } from "react";

import {
  api, ESPECIALIDADES, URGENCIAS_QUE_PUEDE_DECIDIR_UNA_PERSONA, type Detalle, type Especialidad, type Urgencia,
} from "@/lib/api";

interface Propiedades {
  ejecucionId: string;
  detalle: Detalle;
  alGuardar: () => void;
}

export function FormularioDeRevision({ ejecucionId, detalle, alGuardar }: Propiedades) {
  const decisionPrevia = detalle.revision ?? detalle.resultado.decision;
  const urgenciaInicial = decisionPrevia.urgencia === "Revisión humana" ? "Preferente" : decisionPrevia.urgencia;
  const [urgencia, setUrgencia] = useState<Urgencia>(urgenciaInicial);
  const [especialidad, setEspecialidad] = useState<Especialidad>(decisionPrevia.especialidad);
  const [comentario, setComentario] = useState(detalle.revision?.comentario ?? "");
  const [estado, setEstado] = useState<"listo" | "guardando" | "guardado">("listo");
  const [error, setError] = useState<string | null>(null);

  async function guardar(evento: FormEvent) {
    evento.preventDefault();
    setEstado("guardando");
    setError(null);
    try {
      await api.revisar(ejecucionId, detalle.resultado.derivacion_id, urgencia, especialidad, comentario);
      setEstado("guardado");
      alGuardar();
    } catch (falla) {
      setError(falla instanceof Error ? falla.message : String(falla));
      setEstado("listo");
    }
  }

  return (
    <form className="tarjeta formulario" onSubmit={guardar}>
      <h2>Revisión humana</h2>
      <label>
        Urgencia
        <select value={urgencia} onChange={(e) => setUrgencia(e.target.value as Urgencia)}>
          {URGENCIAS_QUE_PUEDE_DECIDIR_UNA_PERSONA.map((opcion) => <option key={opcion}>{opcion}</option>)}
        </select>
      </label>
      <label>
        Especialidad
        <select value={especialidad} onChange={(e) => setEspecialidad(e.target.value as Especialidad)}>
          {ESPECIALIDADES.map((opcion) => <option key={opcion}>{opcion}</option>)}
        </select>
      </label>
      <label>
        Comentario (opcional)
        <textarea value={comentario} onChange={(e) => setComentario(e.target.value)} rows={2} maxLength={1000} />
      </label>
      <button type="submit" disabled={estado === "guardando"}>
        {estado === "guardando" ? "Guardando…" : "Guardar revisión"}
      </button>
      {estado === "guardado" && <span className="exito"> Revisión guardada.</span>}
      {error && <p className="error">{error}</p>}
    </form>
  );
}
