// Resalta en el texto las citas de cada hallazgo, con un color según su estado:
// afirmado (presente ahora), negado ("sin fiebre") o antecedente ("operada hace dos años").
import type { ReactNode } from "react";

import type { EstadoHallazgo, Hallazgo } from "@/lib/api";

interface Tramo {
  inicio: number;
  fin: number;
  hallazgos: Hallazgo[];
}

// Si una misma cita respalda hallazgos con distinto estado, se muestra el más relevante.
const PRIORIDAD_DEL_ESTADO: EstadoHallazgo[] = ["afirmado", "antecedente", "negado"];

function tramosDeLasCitas(texto: string, hallazgos: Hallazgo[]): Tramo[] {
  const hallazgosPorCita = new Map<string, Hallazgo[]>();
  for (const hallazgo of hallazgos) {
    hallazgosPorCita.set(hallazgo.cita, [...(hallazgosPorCita.get(hallazgo.cita) ?? []), hallazgo]);
  }

  const textoEnMinusculas = texto.toLowerCase();
  const tramos: Tramo[] = [];
  for (const [cita, hallazgosDeLaCita] of hallazgosPorCita) {
    const inicio = textoEnMinusculas.indexOf(cita.toLowerCase());
    if (inicio >= 0 && cita.trim()) tramos.push({ inicio, fin: inicio + cita.length, hallazgos: hallazgosDeLaCita });
  }
  tramos.sort((a, b) => a.inicio - b.inicio);

  // sin superposiciones: si dos citas se pisan, se conserva la que empieza antes
  return tramos.filter((tramo, i) => i === 0 || tramo.inicio >= tramos[i - 1].fin);
}

function estadoDelTramo(tramo: Tramo): EstadoHallazgo {
  return PRIORIDAD_DEL_ESTADO.find((estado) => tramo.hallazgos.some((h) => h.estado === estado)) ?? "afirmado";
}

export function TextoResaltado({ texto, hallazgos }: { texto: string; hallazgos: Hallazgo[] }) {
  const partes: ReactNode[] = [];
  let posicion = 0;
  for (const tramo of tramosDeLasCitas(texto, hallazgos)) {
    partes.push(texto.slice(posicion, tramo.inicio));
    const descripcion = tramo.hallazgos.map((h) => `${h.nombre} (${h.estado})`).join(", ");
    partes.push(
      <mark key={tramo.inicio} className={`cita ${estadoDelTramo(tramo)}`} title={descripcion}>
        {texto.slice(tramo.inicio, tramo.fin)}
      </mark>,
    );
    posicion = tramo.fin;
  }
  partes.push(texto.slice(posicion));
  return <p className="texto-clinico">{partes}</p>;
}

export function LeyendaDeEstados() {
  return (
    <p className="leyenda">
      <mark className="cita afirmado">afirmado</mark> <mark className="cita negado">negado</mark>{" "}
      <mark className="cita antecedente">antecedente</mark>
    </p>
  );
}
