"""API HTTP de la demo (FastAPI): un adaptador de entrada que traduce peticiones a casos de uso.

Todas las rutas van bajo /api, la misma ruta que usarán las funciones en Vercel. Los lotes se
procesan en segundo plano: la API responde apenas existe la ejecución y el avance se consulta
contando los resultados ya guardados (no hay estado en memoria que se pierda al reiniciar).
"""
import logging
import threading
from collections.abc import Sequence
from datetime import timedelta
from typing import Any
from uuid import UUID

from fastapi import FastAPI, Form, HTTPException, Response, UploadFile
from fastapi.responses import PlainTextResponse

from triaje.adaptadores.api.esquemas import (
    AnalisisSolicitud,
    ConfiguracionRespuesta,
    DetalleRespuesta,
    EjecucionRespuesta,
    ElementoDeBandejaRespuesta,
    RevisionSolicitud,
)
from triaje.adaptadores.archivos_csv import (
    FormatoDeArchivoInvalido,
    leer_derivaciones,
    leer_derivaciones_desde_texto,
    salida_como_texto,
)
from triaje.adaptadores.archivos_evaluacion import ultimo_informe_por_extractor
from triaje.aplicacion.bandeja import consultar_avance, consultar_bandeja
from triaje.aplicacion.evaluacion.informe import DESCRIPCION_DE_MEDIDAS, a_diccionario
from triaje.aplicacion.procesar_derivaciones import ProcesarDerivaciones
from triaje.aplicacion.puertos import EjecucionDuplicada, ServicioNoDisponible
from triaje.aplicacion.registrar_revision_humana import DerivacionNoEncontrada, registrar_revision_humana
from triaje.configuracion import Configuracion
from triaje.dominio.modelos import Derivacion, Ejecucion, RevisionHumana

registro = logging.getLogger(__name__)
SEGUNDOS_PARA_CREAR_LA_EJECUCION = 15


def crear_api(procesador: ProcesarDerivaciones, configuracion: Configuracion) -> FastAPI:
    repositorio = procesador.repositorio
    duracion_maxima_del_lote = timedelta(seconds=configuracion.segundos_maximos_del_lote)
    api = FastAPI(title="Triaje de derivaciones (demo)", version="0.1.0",
                  description="Datos ficticios. No es una herramienta clínica.")

    @api.get("/api/salud")
    def salud() -> dict[str, str]:
        try:
            repositorio.listar_ejecuciones(limite=1)
        except Exception as error:
            raise HTTPException(503, f"La base de datos no responde: {error}") from error
        return {"estado": "ok"}

    @api.get("/api/configuracion")
    def ver_configuracion() -> ConfiguracionRespuesta:
        return ConfiguracionRespuesta(extractor=procesador.extractor.nombre,
                                      derivaciones_en_paralelo=procesador.derivaciones_en_paralelo)

    @api.get("/api/ejecuciones")
    def listar_ejecuciones() -> list[EjecucionRespuesta]:
        return [_ejecucion_con_avance(ejecucion.id) for ejecucion in repositorio.listar_ejecuciones()]

    def leer_lote(archivo: UploadFile | None) -> list[Derivacion]:
        """El CSV subido (columnas derivacion_id y texto) o, sin archivo, los datos del desafío."""
        try:
            if archivo is None:
                derivaciones = leer_derivaciones(configuracion.ruta_derivaciones_demo)
            else:
                derivaciones = leer_derivaciones_desde_texto(archivo.file.read().decode("utf-8"))
        except (FormatoDeArchivoInvalido, UnicodeDecodeError) as error:
            raise HTTPException(422, f"Archivo inválido: {error}") from error
        if not derivaciones:
            raise HTTPException(422, "El archivo no tiene derivaciones")
        maximo = configuracion.maximo_derivaciones_por_lote
        if maximo and len(derivaciones) > maximo:
            raise HTTPException(422, f"El archivo tiene {len(derivaciones)} derivaciones; "
                                     f"el máximo en esta demo es {maximo}")
        return derivaciones

    @api.post("/api/salida.csv", response_class=PlainTextResponse)
    def procesar_y_entregar_salida(archivo: UploadFile | None = None) -> PlainTextResponse:
        """En una sola llamada: procesa el CSV y responde el salida.csv del desafío.

        Una fila por derivación recibida y en el mismo orden (una que falla sale como Revisión
        humana con confianza 0). Es la decisión del sistema, sin revisiones humanas. El lote queda
        guardado como una ejecución más: su id viene en el encabezado X-Ejecucion-Id."""
        derivaciones = leer_lote(archivo)
        try:
            ejecucion = procesador.procesar_lote(derivaciones)
        except ServicioNoDisponible as error:
            raise HTTPException(503, str(error)) from error
        return _como_salida_csv(ejecucion.id)

    @api.post("/api/ejecuciones", status_code=202)
    def crear_ejecucion(
        respuesta: Response, archivo: UploadFile | None = None, ejecucion_id: str | None = Form(None),
    ) -> EjecucionRespuesta:
        """Procesa el CSV subido (columnas derivacion_id y texto) o, sin archivo, los datos del desafío.

        En local responde 202 apenas empieza y el lote sigue en un hilo. En Vercel lo procesa dentro
        de la petición y responde 201 al terminar; mientras, la interfaz consulta el avance con el
        `ejecucion_id` que ella misma propuso."""
        if ejecucion_id is not None:
            try:
                ejecucion_id = str(UUID(ejecucion_id))
            except ValueError as error:
                raise HTTPException(422, "ejecucion_id debe ser un UUID") from error
        derivaciones = leer_lote(archivo)
        try:
            if configuracion.procesar_en_segundo_plano:
                ejecucion = _procesar_en_segundo_plano(procesador, derivaciones, ejecucion_id)
            else:
                ejecucion = procesador.procesar_lote(derivaciones, ejecucion_id=ejecucion_id)
                respuesta.status_code = 201
        except EjecucionDuplicada as error:
            raise HTTPException(409, str(error)) from error
        except ServicioNoDisponible as error:   # el lote ya quedó marcado como fallido
            raise HTTPException(503, str(error)) from error
        return _ejecucion_con_avance(ejecucion.id)

    @api.get("/api/ejecuciones/{ejecucion_id}")
    def ver_ejecucion(ejecucion_id: str) -> EjecucionRespuesta:
        return _ejecucion_con_avance(ejecucion_id)

    @api.get("/api/ejecuciones/{ejecucion_id}/bandeja")
    def ver_bandeja(ejecucion_id: str) -> list[ElementoDeBandejaRespuesta]:
        _ejecucion_con_avance(ejecucion_id)   # 404 si no existe
        return [ElementoDeBandejaRespuesta(
            derivacion_id=elemento.resultado.derivacion_id,
            urgencia=elemento.urgencia,
            especialidad=elemento.especialidad,
            urgencia_del_sistema=elemento.resultado.decision.urgencia,
            especialidad_del_sistema=elemento.resultado.decision.especialidad,
            confianza=elemento.resultado.decision.confianza,
            explicacion=elemento.resultado.explicacion,
            revisada=elemento.revision is not None,
        ) for elemento in consultar_bandeja(repositorio, ejecucion_id)]

    @api.get("/api/ejecuciones/{ejecucion_id}/derivaciones/{derivacion_id}")
    def ver_derivacion(ejecucion_id: str, derivacion_id: str) -> DetalleRespuesta:
        resultado = repositorio.resultado_de(ejecucion_id, derivacion_id)
        if resultado is None:
            raise HTTPException(404, f"No existe la derivación {derivacion_id} en esa ejecución")
        ejecucion = repositorio.obtener_ejecucion(ejecucion_id)
        return DetalleRespuesta(
            resultado=resultado,
            revision=repositorio.revisiones_de(ejecucion_id).get(derivacion_id),
            url_traza_del_lote=_url_de_la_traza(configuracion, ejecucion),
        )

    @api.post("/api/ejecuciones/{ejecucion_id}/derivaciones/{derivacion_id}/revision", status_code=201)
    def revisar_derivacion(ejecucion_id: str, derivacion_id: str, solicitud: RevisionSolicitud) -> RevisionHumana:
        try:
            return registrar_revision_humana(repositorio, ejecucion_id, derivacion_id,
                                             solicitud.urgencia, solicitud.especialidad, solicitud.comentario)
        except DerivacionNoEncontrada as error:
            raise HTTPException(404, str(error)) from error
        except ValueError as error:
            raise HTTPException(422, str(error)) from error

    @api.get("/api/ejecuciones/{ejecucion_id}/salida.csv", response_class=PlainTextResponse)
    def descargar_salida(ejecucion_id: str) -> PlainTextResponse:
        """La salida del sistema con el formato del desafío (sin las revisiones humanas)."""
        _ejecucion_con_avance(ejecucion_id)
        return _como_salida_csv(ejecucion_id)

    def _como_salida_csv(ejecucion_id: str) -> PlainTextResponse:
        # Los resultados vuelven en el orden en que se guardaron, que es el de la entrada
        contenido = salida_como_texto(repositorio.resultados_de(ejecucion_id))
        return PlainTextResponse(contenido, media_type="text/csv; charset=utf-8", headers={
            "Content-Disposition": f'attachment; filename="salida_{ejecucion_id[:8]}.csv"',
            "X-Ejecucion-Id": ejecucion_id,
        })

    @api.post("/api/analizar")
    def analizar_texto(solicitud: AnalisisSolicitud) -> DetalleRespuesta:
        """Analiza un texto suelto sin guardarlo. Se anonimiza antes de cualquier otro paso."""
        try:
            resultado = procesador.procesar_derivacion(Derivacion(id="analisis", texto=solicitud.texto))
        except ServicioNoDisponible as error:
            raise HTTPException(503, str(error)) from error
        return DetalleRespuesta(resultado=resultado)

    @api.get("/api/evaluaciones")
    def ver_evaluaciones() -> list[dict[str, Any]]:
        """El último informe de calidad de cada extractor, con sus criterios de aprobación."""
        return [{
            **a_diccionario(informe),
            "descripciones": DESCRIPCION_DE_MEDIDAS,
            "criterios": [{
                "descripcion": resultado.criterio.descripcion,
                "umbral": resultado.criterio.umbral_legible(),
                "resultado": str(resultado.medida) if resultado.medida else None,
                "cumple": resultado.cumple,
            } for resultado in informe.criterios],
        } for informe in ultimo_informe_por_extractor(configuracion.carpeta_evaluaciones)]

    def _ejecucion_con_avance(ejecucion_id: str) -> EjecucionRespuesta:
        avance = consultar_avance(repositorio, ejecucion_id, duracion_maxima_del_lote)
        if avance is None:
            raise HTTPException(404, f"No existe la ejecución {ejecucion_id}")
        ejecucion = avance.ejecucion
        return EjecucionRespuesta(id=ejecucion.id, iniciada_en=ejecucion.iniciada_en,
                                  finalizada_en=ejecucion.finalizada_en, estado=ejecucion.estado,
                                  extractor=ejecucion.extractor, total=avance.total, procesadas=avance.procesadas)

    return api


def _procesar_en_segundo_plano(
    procesador: ProcesarDerivaciones, derivaciones: Sequence[Derivacion], ejecucion_id: str | None,
) -> Ejecucion:
    """Inicia el lote en un hilo y devuelve la ejecución apenas existe en la base."""
    ejecucion_creada = threading.Event()
    creada: list[Ejecucion] = []
    error_al_crear: list[Exception] = []

    def al_iniciar(ejecucion: Ejecucion) -> None:
        creada.append(ejecucion)
        ejecucion_creada.set()

    def procesar() -> None:
        try:
            procesador.procesar_lote(derivaciones, al_iniciar=al_iniciar, ejecucion_id=ejecucion_id)
        except EjecucionDuplicada as error:   # no llegó a crearse: se informa a quien lo pidió
            error_al_crear.append(error)
        except Exception:   # la ejecución ya quedó como fallida y el error en el log
            registro.exception("El lote en segundo plano terminó con error")
        finally:
            ejecucion_creada.set()

    threading.Thread(target=procesar, name="lote", daemon=True).start()
    ejecucion_creada.wait(SEGUNDOS_PARA_CREAR_LA_EJECUCION)
    if error_al_crear:
        raise error_al_crear[0]
    if not creada:
        raise HTTPException(503, "No se pudo iniciar el lote; revisa el log de la API")
    return creada[0]


def _url_de_la_traza(configuracion: Configuracion, ejecucion: Ejecucion | None) -> str | None:
    if not (configuracion.url_trazas and ejecucion and ejecucion.trace_id):
        return None
    return configuracion.url_trazas.rstrip("/") + "/" + ejecucion.trace_id
