"use client";
// Bandeja priorizada: procesa un lote, muestra el avance en vivo y lista las derivaciones en el
// orden en que conviene atenderlas (Urgente, Revisión humana, Preferente, Regular).
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useMemo, useState } from "react";

import { InsigniaDeUrgencia } from "@/componentes/InsigniaDeUrgencia";
import {
  api, ErrorDeLaApi, ESPECIALIDADES, URGENCIAS, type ElementoDeBandeja, type Ejecucion, type Especialidad,
  type Urgencia,
} from "@/lib/api";

const MILISEGUNDOS_ENTRE_CONSULTAS = 1000;
// Un lote recién pedido puede tardar unos segundos en existir (en Vercel, lo que demora en arrancar la función)
const CONSULTAS_MIENTRAS_SE_CREA_EL_LOTE = 30;

export default function PaginaBandeja() {
  return <Suspense><Bandeja /></Suspense>;
}

function Bandeja() {
  const router = useRouter();
  const [ejecuciones, setEjecuciones] = useState<Ejecucion[]>([]);
  // Única fuente de verdad: la ejecución de la URL o, si no hay, la más reciente
  const ejecucionId = useSearchParams().get("ejecucion") ?? ejecuciones[0]?.id ?? null;
  const [ejecucion, setEjecucion] = useState<Ejecucion | null>(null);
  const [bandeja, setBandeja] = useState<ElementoDeBandeja[]>([]);
  const [filtroUrgencia, setFiltroUrgencia] = useState<Urgencia | "">("");
  const [filtroEspecialidad, setFiltroEspecialidad] = useState<Especialidad | "">("");
  const [busqueda, setBusqueda] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [iniciando, setIniciando] = useState(false);

  const mostrarError = (falla: unknown) => setError(falla instanceof Error ? falla.message : String(falla));

  const actualizarLista = useCallback(() => api.listarEjecuciones().then(setEjecuciones).catch(mostrarError), []);
  useEffect(() => { actualizarLista(); }, [actualizarLista]);

  // Carga la ejecución elegida y, mientras está en curso, la vuelve a consultar cada segundo.
  // Al terminar, refresca la lista para que el selector muestre el estado final.
  useEffect(() => {
    if (!ejecucionId) return;
    let cancelado = false;
    let temporizador: ReturnType<typeof setTimeout>;
    let consultasSinLote = 0;
    setEjecucion(null);
    setBandeja([]);
    const consultar = async () => {
      try {
        const [actual, elementos] = await Promise.all([api.verEjecucion(ejecucionId), api.verBandeja(ejecucionId)]);
        if (cancelado) return;
        setEjecucion(actual);
        setBandeja(elementos);
        if (actual.estado === "en curso") temporizador = setTimeout(consultar, MILISEGUNDOS_ENTRE_CONSULTAS);
        else actualizarLista();
      } catch (falla) {
        const elLoteAunNoExiste = falla instanceof ErrorDeLaApi && falla.estado === 404;
        if (!cancelado && elLoteAunNoExiste && ++consultasSinLote < CONSULTAS_MIENTRAS_SE_CREA_EL_LOTE) {
          temporizador = setTimeout(consultar, MILISEGUNDOS_ENTRE_CONSULTAS);
        } else {
          mostrarError(falla);
        }
      }
    };
    consultar();
    return () => { cancelado = true; clearTimeout(temporizador); };
  }, [ejecucionId, actualizarLista]);

  async function procesar(archivo?: File) {
    const ejecucionNueva = crypto.randomUUID();
    setIniciando(true);
    setError(null);
    router.replace(`/?ejecucion=${ejecucionNueva}`);   // la bandeja empieza a consultar su avance
    try {
      await api.procesar(ejecucionNueva, archivo);
    } catch (falla) {
      mostrarError(falla);
      router.replace("/");
    } finally {
      setIniciando(false);
      actualizarLista();
    }
  }

  const visibles = useMemo(() => bandeja.filter((elemento) =>
    (!filtroUrgencia || elemento.urgencia === filtroUrgencia)
    && (!filtroEspecialidad || elemento.especialidad === filtroEspecialidad)
    && (!busqueda || `${elemento.derivacion_id} ${elemento.explicacion}`.toLowerCase().includes(busqueda.toLowerCase())),
  ), [bandeja, filtroUrgencia, filtroEspecialidad, busqueda]);

  return (
    <>
      <h1>Bandeja de derivaciones</h1>

      <div className="barra-de-acciones">
        <button onClick={() => procesar()} disabled={iniciando}>
          {iniciando ? "Procesando…" : "Procesar las derivaciones del desafío"}
        </button>
        <label className="boton secundario">
          Subir un CSV
          <input type="file" accept=".csv" hidden
                 onChange={(e) => e.target.files?.[0] && procesar(e.target.files[0])} />
        </label>
        {ejecuciones.length > 0 && (
          <select value={ejecucionId ?? ""} onChange={(e) => router.replace(`/?ejecucion=${e.target.value}`)}>
            {ejecuciones.map((e) => (
              <option key={e.id} value={e.id}>
                {new Date(e.iniciada_en).toLocaleString("es-CL")} · {etiquetaDelExtractor(e.extractor)} · {e.estado}
              </option>
            ))}
          </select>
        )}
        {ejecucion?.estado === "terminada" && (
          <a className="boton secundario" href={api.urlDeLaSalida(ejecucion.id)}>Descargar salida.csv</a>
        )}
      </div>

      {error && <p className="error">{error}</p>}
      {!ejecucionId && !error && <p className="tenue">Todavía no hay ejecuciones. Procesa las derivaciones del desafío.</p>}
      {ejecucionId && !ejecucion && !error && <p className="tenue">Cargando…</p>}
      {ejecucion && <EstadoDelLote ejecucion={ejecucion} bandeja={bandeja} />}

      {ejecucion && bandeja.length > 0 && (
        <>
          <div className="barra-de-acciones">
            <select value={filtroUrgencia} onChange={(e) => setFiltroUrgencia(e.target.value as Urgencia | "")}>
              <option value="">Todas las urgencias</option>
              {URGENCIAS.map((u) => <option key={u}>{u}</option>)}
            </select>
            <select value={filtroEspecialidad}
                    onChange={(e) => setFiltroEspecialidad(e.target.value as Especialidad | "")}>
              <option value="">Todas las especialidades</option>
              {ESPECIALIDADES.map((e) => <option key={e}>{e}</option>)}
            </select>
            <input placeholder="Buscar por id o explicación" value={busqueda}
                   onChange={(e) => setBusqueda(e.target.value)} />
            <span className="tenue">{visibles.length} de {bandeja.length}</span>
          </div>

          <table>
            <thead>
              <tr><th>Urgencia</th><th>Derivación</th><th>Especialidad</th><th>Confianza</th><th>Explicación</th></tr>
            </thead>
            <tbody>
              {visibles.map((elemento) => (
                <tr key={elemento.derivacion_id} className="fila">
                  <td>
                    <InsigniaDeUrgencia urgencia={elemento.urgencia} />
                    {elemento.revisada && <div className="tenue">revisada</div>}
                  </td>
                  <td>
                    <Link href={`/derivaciones/${ejecucion.id}/${elemento.derivacion_id}`}>
                      {elemento.derivacion_id}
                    </Link>
                  </td>
                  <td>{elemento.especialidad}</td>
                  <td>{Math.round(elemento.confianza * 100)} %</td>
                  <td className="tenue">{elemento.explicacion}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}
    </>
  );
}

function EstadoDelLote({ ejecucion, bandeja }: { ejecucion: Ejecucion; bandeja: ElementoDeBandeja[] }) {
  const porcentaje = ejecucion.total ? Math.round((ejecucion.procesadas / ejecucion.total) * 100) : 0;
  const porUrgencia = URGENCIAS.map((urgencia) => ({
    urgencia, cantidad: bandeja.filter((e) => e.urgencia === urgencia).length,
  }));

  return (
    <>
      {ejecucion.estado === "en curso" && (
        <>
          <p className="tenue">Procesando: {ejecucion.procesadas} de {ejecucion.total ?? "?"} derivaciones…</p>
          <div className="avance"><div style={{ width: `${porcentaje}%` }} /></div>
        </>
      )}
      {ejecucion.estado === "fallida" && (
        <p className="error">El lote se detuvo por un error (revisa el log de la API). Se muestran las ya procesadas.</p>
      )}
      <div className="resumen">
        {porUrgencia.map(({ urgencia, cantidad }) => (
          <div key={urgencia} className="tarjeta">
            <strong>{cantidad}</strong>
            <InsigniaDeUrgencia urgencia={urgencia} />
          </div>
        ))}
      </div>
    </>
  );
}

/** "léxico", "agentes · gemma4:e4b" o, en Vercel, "agentes · gemma4:e4b grabado o gemma-4-26b-a4b-it". */
function etiquetaDelExtractor(extractor: string): string {
  if (!extractor.startsWith("agentes")) return "léxico";
  const modelo = extractor.split("]/")[1] ?? extractor;   // lo que sigue a agentes[skills]/
  const [grabado, remoto] = modelo.split(" (grabado), si no ");
  const sinProveedor = (nombre: string) => nombre.split("/").pop();
  return remoto
    ? `agentes · ${sinProveedor(grabado)} grabado o ${sinProveedor(remoto)}`
    : `agentes · ${sinProveedor(modelo)}`;
}
