// Cliente de la API: tipos con la misma forma que las respuestas de FastAPI y una función por ruta.

export type Urgencia = "Urgente" | "Preferente" | "Regular" | "Revisión humana";
export type Especialidad =
  | "Cardiología" | "Traumatología" | "Dermatología" | "Gastroenterología" | "Salud mental" | "Otra";
export type EstadoHallazgo = "afirmado" | "negado" | "antecedente";
export type EstadoEjecucion = "en curso" | "terminada" | "fallida";

export const URGENCIAS: Urgencia[] = ["Urgente", "Revisión humana", "Preferente", "Regular"];
export const URGENCIAS_QUE_PUEDE_DECIDIR_UNA_PERSONA: Urgencia[] = ["Urgente", "Preferente", "Regular"];
export const ESPECIALIDADES: Especialidad[] = [
  "Cardiología", "Traumatología", "Dermatología", "Gastroenterología", "Salud mental", "Otra",
];

export interface Ejecucion {
  id: string;
  iniciada_en: string;
  finalizada_en: string | null;
  estado: EstadoEjecucion;
  extractor: string;
  total: number | null;
  procesadas: number;
}

export interface ElementoDeBandeja {
  derivacion_id: string;
  urgencia: Urgencia;
  especialidad: Especialidad;
  urgencia_del_sistema: Urgencia;
  especialidad_del_sistema: Especialidad;
  confianza: number;
  explicacion: string;
  revisada: boolean;
}

export interface Hallazgo {
  nombre: string;
  estado: EstadoHallazgo;
  cita: string;
}

/** Lo que el texto describe y el catálogo no nombra ("temblores"). */
export interface HallazgoFueraDeCatalogo {
  descripcion: string;
  estado: EstadoHallazgo;
  cita: string;
  sistema: string;
}

/** Lectura de un agente según las definiciones generales de la guía, con su cita. */
export interface Inferencia {
  fuente: string;
  urgencia: Urgencia;
  razon: string;
  cita: string;
}

export interface Extraccion {
  hallazgos: Hallazgo[];
  otros_hallazgos: HallazgoFueraDeCatalogo[];
  inferencias: Inferencia[];
  agudeza: string;
  intensidad: string;
  evolucion: string;
  impacto_funcional: boolean;
  tipo_consulta: string;
  especialidad_mencionada: string | null;
  dudas: string[];
  pasos: string[];
}

export interface Resultado {
  derivacion_id: string;
  texto_anonimizado: { texto: string; entidades_ocultadas: Record<string, number> };
  texto_clinico: string;
  extraccion: Extraccion;
  decision: {
    urgencia: Urgencia;
    especialidad: Especialidad;
    motivo: string;
    evidencia: string | null;
    confianza: number;
  };
  explicacion: string;
  extractor: string;
}

export interface RevisionHumana {
  derivacion_id: string;
  urgencia: Urgencia;
  especialidad: Especialidad;
  comentario: string;
  revisada_en: string;
}

export interface Detalle {
  resultado: Resultado;
  revision: RevisionHumana | null;
  url_traza_del_lote: string | null;
}

export interface CriterioEvaluado {
  descripcion: string;
  umbral: string;
  resultado: string | null;
  cumple: boolean | null;
}

export interface InformeDeCalidad {
  extractor: string;
  fecha: string;
  aprobado: boolean;
  medidas: Record<string, { cantidad: number; total: number }>;
  descripciones: Record<string, string>;
  criterios: CriterioEvaluado[];
}

/** Error de la API con su código HTTP (p. ej., 404 mientras un lote recién pedido aún no existe). */
export class ErrorDeLaApi extends Error {
  constructor(mensaje: string, readonly estado: number) {
    super(mensaje);
  }
}

async function pedir<T>(ruta: string, opciones?: RequestInit): Promise<T> {
  const respuesta = await fetch(ruta, { cache: "no-store", ...opciones });
  if (!respuesta.ok) {
    const cuerpo = await respuesta.json().catch(() => null);
    const detalle = typeof cuerpo?.detail === "string" ? cuerpo.detail : `error ${respuesta.status}`;
    throw new ErrorDeLaApi(detalle, respuesta.status);
  }
  return respuesta.json() as Promise<T>;
}

function enviarJson(cuerpo: unknown): RequestInit {
  return { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(cuerpo) };
}

export const api = {
  listarEjecuciones: () => pedir<Ejecucion[]>("/api/ejecuciones"),

  /** En local responde apenas empieza el lote; en Vercel, cuando termina. El id lo propone la
   *  interfaz para poder mostrar el avance en ambos casos. */
  procesar: (ejecucionId: string, archivo?: File) => {
    const formulario = new FormData();
    formulario.append("ejecucion_id", ejecucionId);
    if (archivo) formulario.append("archivo", archivo);
    return pedir<Ejecucion>("/api/ejecuciones", { method: "POST", body: formulario });
  },

  verEjecucion: (ejecucionId: string) => pedir<Ejecucion>(`/api/ejecuciones/${ejecucionId}`),

  verBandeja: (ejecucionId: string) => pedir<ElementoDeBandeja[]>(`/api/ejecuciones/${ejecucionId}/bandeja`),

  verDetalle: (ejecucionId: string, derivacionId: string) =>
    pedir<Detalle>(`/api/ejecuciones/${ejecucionId}/derivaciones/${derivacionId}`),

  revisar: (ejecucionId: string, derivacionId: string, urgencia: Urgencia, especialidad: Especialidad,
            comentario: string) =>
    pedir<RevisionHumana>(`/api/ejecuciones/${ejecucionId}/derivaciones/${derivacionId}/revision`,
      enviarJson({ urgencia, especialidad, comentario })),

  analizar: (texto: string) => pedir<Detalle>("/api/analizar", enviarJson({ texto })),

  verEvaluaciones: () => pedir<InformeDeCalidad[]>("/api/evaluaciones"),

  urlDeLaSalida: (ejecucionId: string) => `/api/ejecuciones/${ejecucionId}/salida.csv`,
};
