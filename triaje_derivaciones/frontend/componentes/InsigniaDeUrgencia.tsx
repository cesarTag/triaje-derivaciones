import type { Urgencia } from "@/lib/api";

const CLASE_POR_URGENCIA: Record<Urgencia, string> = {
  "Urgente": "insignia urgente",
  "Revisión humana": "insignia revision",
  "Preferente": "insignia preferente",
  "Regular": "insignia regular",
};

export function InsigniaDeUrgencia({ urgencia }: { urgencia: Urgencia }) {
  return <span className={CLASE_POR_URGENCIA[urgencia]}>{urgencia}</span>;
}
