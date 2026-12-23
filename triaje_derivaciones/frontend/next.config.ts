import type { NextConfig } from "next";

// En local, las peticiones a /api se redirigen a FastAPI (así no hace falta configurar CORS).
// En Vercel no: vercel.json envía /api al servicio de Python antes de que llegue a Next.js.
const enVercel = Boolean(process.env.VERCEL);
const urlDeLaApi = process.env.TRIAJE_API_URL ?? "http://localhost:8000";

// Con agentes, analizar un texto son 3 llamadas seguidas al modelo (más reintentos): con Gemma en
// local puede tardar minutos. El proxy de Next.js corta a los 30 s por defecto ("socket hang up").
const MILISEGUNDOS_DE_ESPERA_DE_LA_API = 10 * 60 * 1000;

const configuracion: NextConfig = {
  experimental: { proxyTimeout: MILISEGUNDOS_DE_ESPERA_DE_LA_API },
  async rewrites() {
    return enVercel ? [] : [{ source: "/api/:ruta*", destination: `${urlDeLaApi}/api/:ruta*` }];
  },
};

export default configuracion;
