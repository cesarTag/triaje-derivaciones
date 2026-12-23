import type { Metadata } from "next";
import Link from "next/link";
import type { ReactNode } from "react";

import "./globals.css";

export const metadata: Metadata = {
  title: "Triaje de derivaciones (demo)",
  description: "Clasificación y priorización de derivaciones clínicas ficticias",
};

export default function Plantilla({ children }: { children: ReactNode }) {
  return (
    <html lang="es">
      <body>
        <header className="encabezado">
          <strong>Triaje de derivaciones</strong>
          <nav>
            <Link href="/">Bandeja</Link>
            <Link href="/analizar">Probar un texto</Link>
            <Link href="/evaluacion">Evaluación</Link>
          </nav>
        </header>
        <p className="aviso">Demo con datos 100 % ficticios. No es una herramienta clínica.</p>
        <main>{children}</main>
      </body>
    </html>
  );
}
