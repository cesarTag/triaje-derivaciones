"use client";
// Probar un texto suelto: útil para mostrar al cliente cómo responde el sistema a casos nuevos.
// El texto se anonimiza en el servidor antes de cualquier otro paso y no se guarda.
import { type FormEvent, useEffect, useState } from "react";

import { DetalleDeDerivacion } from "@/componentes/DetalleDeDerivacion";
import { api, type Detalle } from "@/lib/api";

const EJEMPLOS = [
  "Paciente Ana Pérez Soto, se desmayó en la calle y refiere el corazón muy acelerado.",
  "Niega dolor torácico, sudoración o desmayos; consulta por cansancio.",
  "Fractura expuesta de tibia operada hace dos años, control con buena movilidad.",
  "Dolor de hombro persistente que limita el trabajo, sin mejoría tras seis semanas de tratamiento.",
];

export default function PaginaAnalizar() {
  const [texto, setTexto] = useState(EJEMPLOS[0]);
  const [detalle, setDetalle] = useState<Detalle | null>(null);
  const [analizando, setAnalizando] = useState(false);
  const [segundosEsperando, setSegundosEsperando] = useState(0);
  const [error, setError] = useState<string | null>(null);

  // Con agentes son varias llamadas al modelo: el contador muestra que sigue trabajando
  useEffect(() => {
    if (!analizando) return;
    setSegundosEsperando(0);
    const intervalo = setInterval(() => setSegundosEsperando((segundos) => segundos + 1), 1000);
    return () => clearInterval(intervalo);
  }, [analizando]);

  async function analizar(evento: FormEvent) {
    evento.preventDefault();
    setAnalizando(true);
    setError(null);
    try {
      setDetalle(await api.analizar(texto));
    } catch (falla) {
      setError(falla instanceof Error ? falla.message : String(falla));
    } finally {
      setAnalizando(false);
    }
  }

  return (
    <>
      <h1>Probar un texto</h1>
      <form className="tarjeta" onSubmit={analizar}>
        <textarea className="grande" value={texto} onChange={(e) => setTexto(e.target.value)} maxLength={5000} />
        <div className="ejemplos">
          {EJEMPLOS.map((ejemplo) => (
            <button key={ejemplo} type="button" onClick={() => setTexto(ejemplo)}>{ejemplo.slice(0, 45)}…</button>
          ))}
        </div>
        <button type="submit" disabled={analizando || texto.trim().length < 3}>
          {analizando ? `Analizando… ${segundosEsperando} s` : "Analizar"}
        </button>
        <span className="tenue">
          {analizando ? " Con agentes son 3 llamadas al modelo; puede tardar un poco." : " El texto no se guarda."}
        </span>
      </form>
      {error && <p className="error">{error}</p>}
      {detalle && <DetalleDeDerivacion detalle={detalle} />}
    </>
  );
}
