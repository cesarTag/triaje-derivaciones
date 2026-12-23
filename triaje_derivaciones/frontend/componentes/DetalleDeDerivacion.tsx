// Todo lo que el sistema sabe de una derivación: la decisión, la evidencia resaltada en el texto,
// los hallazgos, las dudas y cómo se obtuvo la extracción. Lo usan el detalle y "Probar un texto".
import type { Detalle } from "@/lib/api";

import { InsigniaDeUrgencia } from "./InsigniaDeUrgencia";
import { LeyendaDeEstados, TextoResaltado } from "./TextoResaltado";

export function DetalleDeDerivacion({ detalle }: { detalle: Detalle }) {
  const { resultado, revision, url_traza_del_lote: urlDeLaTraza } = detalle;
  const { decision, extraccion } = resultado;
  const datosOcultados = Object.entries(resultado.texto_anonimizado.entidades_ocultadas);

  return (
    <div className="detalle">
      <section className="tarjeta">
        <h2>Decisión del sistema</h2>
        <p className="decision">
          <InsigniaDeUrgencia urgencia={decision.urgencia} />
          <span>{decision.especialidad}</span>
          <span className="tenue">confianza {Math.round(decision.confianza * 100)} %</span>
        </p>
        <p>{resultado.explicacion}</p>
        {revision && (
          <p className="revisada">
            Revisada por una persona: <InsigniaDeUrgencia urgencia={revision.urgencia} /> {revision.especialidad}
            {revision.comentario && <> — «{revision.comentario}»</>}
          </p>
        )}
      </section>

      <section className="tarjeta">
        <h2>Texto clínico</h2>
        <TextoResaltado texto={resultado.texto_clinico || resultado.texto_anonimizado.texto}
                        hallazgos={[...extraccion.hallazgos, ...extraccion.otros_hallazgos.map((h) => (
                          { nombre: h.descripcion, estado: h.estado, cita: h.cita }))]} />
        <LeyendaDeEstados />
        <details>
          <summary>Texto completo anonimizado</summary>
          <p className="tenue">{resultado.texto_anonimizado.texto}</p>
          {datosOcultados.length > 0 && (
            <p className="tenue">
              Datos personales ocultados: {datosOcultados.map(([tipo, cantidad]) => `${tipo} (${cantidad})`).join(", ")}
            </p>
          )}
        </details>
      </section>

      <section className="tarjeta">
        <h2>Hallazgos</h2>
        {extraccion.hallazgos.length === 0 ? <p className="tenue">No se identificaron hallazgos.</p> : (
          <table>
            <thead><tr><th>Hallazgo</th><th>Estado</th><th>Cita</th></tr></thead>
            <tbody>
              {extraccion.hallazgos.map((hallazgo) => (
                <tr key={`${hallazgo.nombre}-${hallazgo.estado}`}>
                  <td>{hallazgo.nombre}</td>
                  <td><mark className={`cita ${hallazgo.estado}`}>{hallazgo.estado}</mark></td>
                  <td className="tenue">«{hallazgo.cita}»</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        {extraccion.otros_hallazgos.length > 0 && (
          <>
            <h3>Fuera del catálogo</h3>
            <table>
              <thead><tr><th>Hallazgo</th><th>Estado</th><th>Sistema</th><th>Cita</th></tr></thead>
              <tbody>
                {extraccion.otros_hallazgos.map((hallazgo) => (
                  <tr key={`${hallazgo.descripcion}-${hallazgo.estado}`}>
                    <td>{hallazgo.descripcion}</td>
                    <td><mark className={`cita ${hallazgo.estado}`}>{hallazgo.estado}</mark></td>
                    <td>{hallazgo.sistema}</td>
                    <td className="tenue">«{hallazgo.cita}»</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </>
        )}
        <dl className="dimensiones">
          <dt>Agudeza</dt><dd>{extraccion.agudeza}</dd>
          <dt>Intensidad</dt><dd>{extraccion.intensidad}</dd>
          <dt>Evolución</dt><dd>{extraccion.evolucion}</dd>
          <dt>Limita la vida diaria</dt><dd>{extraccion.impacto_funcional ? "sí" : "no"}</dd>
          <dt>Tipo de consulta</dt><dd>{extraccion.tipo_consulta}</dd>
          {extraccion.especialidad_mencionada && <><dt>Especialidad mencionada</dt>
            <dd>{extraccion.especialidad_mencionada}</dd></>}
        </dl>
      </section>

      <section className="tarjeta">
        <h2>Cómo se decidió</h2>
        <ol className="pasos">
          {extraccion.pasos.map((paso, i) => <li key={i}>{paso}</li>)}
          <li>decisión: {decision.motivo}</li>
        </ol>
        {extraccion.inferencias.length > 0 && (
          <>
            <h3>Lecturas según las definiciones de la guía</h3>
            <p className="tenue">Se toma la más alta: una urgencia con cita no baja por dudas ni desacuerdos.</p>
            <ul className="pasos">
              {extraccion.inferencias.map((inferencia, i) => (
                <li key={i}>
                  <InsigniaDeUrgencia urgencia={inferencia.urgencia} /> {inferencia.fuente}: {inferencia.razon}
                  <span className="tenue"> · «{inferencia.cita}»</span>
                </li>
              ))}
            </ul>
          </>
        )}
        {extraccion.dudas.length > 0 && (
          <div className="dudas">
            <strong>{decision.urgencia === "Revisión humana"
              ? "Dudas que la enviaron a revisión:" : "Dudas registradas (no cambian la urgencia):"}</strong>
            <ul>{extraccion.dudas.map((duda, i) => <li key={i}>{duda}</li>)}</ul>
          </div>
        )}
        <p className="tenue">
          Extractor: <code>{resultado.extractor}</code>
          {urlDeLaTraza && <> · <a href={urlDeLaTraza} target="_blank" rel="noreferrer">ver la traza del lote</a></>}
        </p>
      </section>
    </div>
  );
}
