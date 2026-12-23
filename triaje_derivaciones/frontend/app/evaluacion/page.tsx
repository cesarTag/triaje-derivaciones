"use client";
// Evaluación de calidad: el último informe de cada extractor, con sus criterios de aprobación y
// una tabla para comparar modelos o versiones de prompt.
import { useEffect, useState } from "react";

import { api, type InformeDeCalidad } from "@/lib/api";

const ICONO = { true: "✅", false: "❌", null: "—" } as const;

export default function PaginaEvaluacion() {
  const [informes, setInformes] = useState<InformeDeCalidad[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.verEvaluaciones().then(setInformes)
      .catch((falla) => setError(falla instanceof Error ? falla.message : String(falla)));
  }, []);

  if (error) return <p className="error">{error}</p>;
  if (!informes) return <p className="tenue">Cargando…</p>;
  if (informes.length === 0) {
    return (
      <>
        <h1>Evaluación de calidad</h1>
        <p className="tenue">Todavía no hay informes. Corre <code>make evaluar-calidad</code> o{" "}
          <code>make evaluar-calidad-agentes</code>.</p>
      </>
    );
  }

  const medidas = Object.keys(informes[0].descripciones).filter((nombre) => informes.some((i) => nombre in i.medidas));

  return (
    <>
      <h1>Evaluación de calidad</h1>

      {informes.map((informe) => (
        <section key={informe.extractor} className="tarjeta">
          <h2>{informe.aprobado ? "✅ Aprobado" : "❌ No aprobado"} · <code>{informe.extractor}</code></h2>
          <p className="tenue">{new Date(informe.fecha).toLocaleString("es-CL")}</p>
          <table>
            <thead><tr><th></th><th>Criterio</th><th>Umbral</th><th>Resultado</th></tr></thead>
            <tbody>
              {informe.criterios.map((criterio) => (
                <tr key={criterio.descripcion}>
                  <td>{ICONO[String(criterio.cumple) as keyof typeof ICONO]}</td>
                  <td>{criterio.descripcion}</td>
                  <td>{criterio.umbral}</td>
                  <td>{criterio.resultado ?? "no medido"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      ))}

      {informes.length > 1 && (
        <section className="tarjeta">
          <h2>Comparación</h2>
          <table>
            <thead>
              <tr><th>Medida</th>{informes.map((i) => <th key={i.extractor}><code>{i.extractor}</code></th>)}</tr>
            </thead>
            <tbody>
              {medidas.map((nombre) => (
                <tr key={nombre}>
                  <td>{informes[0].descripciones[nombre]}</td>
                  {informes.map((i) => {
                    const medida = i.medidas[nombre];
                    return <td key={i.extractor}>{medida ? `${medida.cantidad} de ${medida.total}` : "—"}</td>;
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}
    </>
  );
}
