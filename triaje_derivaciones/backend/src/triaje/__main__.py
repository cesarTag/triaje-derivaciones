"""Línea de comandos.

    triaje aprender-frases-administrativas datos/derivaciones.csv
    triaje procesar datos/derivaciones.csv --salida resultados/salida.csv
    triaje evaluar datos/etiquetas.csv [--ejecucion ID]
    triaje analizar "Vómitos con sangre desde anoche."   (una derivación, sin guardarla)
    triaje evaluar-calidad                               (conjuntos dorado y de robustez)
    triaje comparar-evaluaciones                         (último informe de cada extractor)

La salida para personas va a stdout; los registros en JSON van a stderr.
"""
import argparse
import json
import sys
from collections import Counter
from pathlib import Path

from triaje.adaptadores.anonimizador_regex import AnonimizadorRegex
from triaje.adaptadores.archivos_csv import escribir_salida, leer_derivaciones, leer_etiquetas
from triaje.adaptadores.archivos_evaluacion import (
    guardar_informe,
    leer_conjunto_dorado,
    leer_conjunto_robustez,
    leer_informe,
    ultimo_informe_por_extractor,
)
from triaje.adaptadores.extractor_agentes.evaluacion_verificador import casos_para_verificador, evaluar_verificador
from triaje.adaptadores.llm.cache import RespuestaNoGrabada
from triaje.adaptadores.selector_texto_clinico import aprender_frases_administrativas
from triaje.adaptadores.telemetria import configurar_registros, configurar_trazas
from triaje.adaptadores.validar_salida import revisar_salida
from triaje.aplicacion.evaluacion.evaluar_calidad import evaluar_calidad
from triaje.aplicacion.evaluacion.informe import a_markdown, tabla_comparativa
from triaje.aplicacion.evaluar_resultados import evaluar, formatear_reporte
from triaje.aplicacion.puertos import ServicioNoDisponible
from triaje.composicion import (
    crear_modelo_con_avance,
    crear_procesador,
    crear_procesador_de_evaluacion,
    crear_repositorio,
    crear_verificador,
)
from triaje.configuracion import Configuracion
from triaje.dominio.modelos import Derivacion


def comando_aprender_frases_administrativas(argumentos: argparse.Namespace, configuracion: Configuracion) -> int:
    anonimizador = AnonimizadorRegex()
    derivaciones = leer_derivaciones(argumentos.derivaciones)
    textos = [anonimizador.anonimizar(derivacion.texto).texto for derivacion in derivaciones]
    minimo = configuracion.minimo_repeticiones_frase_administrativa
    frases = aprender_frases_administrativas(textos, minimo)

    ruta = configuracion.ruta_frases_administrativas
    ruta.parent.mkdir(parents=True, exist_ok=True)
    encabezado = (f"# Frases que aparecen en al menos {minimo} derivaciones distintas de {argumentos.derivaciones}.\n"
                  "# Generado con: triaje aprender-frases-administrativas. Las líneas con # se ignoran.\n")
    ruta.write_text(encabezado + "\n".join(frases) + "\n", encoding="utf-8")
    print(f"{len(frases)} frases administrativas guardadas en {ruta}")
    return 0


def comando_procesar(argumentos: argparse.Namespace, configuracion: Configuracion) -> int:
    derivaciones = leer_derivaciones(argumentos.derivaciones)
    ejecucion = crear_procesador(configuracion).procesar_lote(derivaciones)
    resultados = crear_repositorio(configuracion).resultados_de(ejecucion.id)
    escribir_salida(argumentos.salida, resultados)

    por_urgencia = Counter(resultado.decision.urgencia.value for resultado in resultados)
    print(f"Ejecución {ejecucion.id} ({ejecucion.extractor}): {len(resultados)} derivaciones procesadas")
    for urgencia, cantidad in por_urgencia.most_common():
        print(f"  {urgencia:<16} {cantidad}")
    print(f"Salida: {argumentos.salida}")
    if ejecucion.trace_id:
        print(f"Traza:  {ejecucion.trace_id}")
    return 0


def comando_evaluar(argumentos: argparse.Namespace, configuracion: Configuracion) -> int:
    repositorio = crear_repositorio(configuracion)
    ejecucion_id = argumentos.ejecucion
    if ejecucion_id is None:
        ultima = repositorio.ultima_ejecucion_terminada()
        if ultima is None:
            print("No hay ejecuciones terminadas. Corre primero: triaje procesar <derivaciones.csv>", file=sys.stderr)
            return 1
        ejecucion_id = ultima.id

    resultados = repositorio.resultados_de(ejecucion_id)
    if not resultados:
        print(f"La ejecución {ejecucion_id} no tiene resultados.", file=sys.stderr)
        return 1
    print(f"Evaluación de la ejecución {ejecucion_id} ({resultados[0].extractor})\n")
    print(formatear_reporte(evaluar(resultados, leer_etiquetas(argumentos.etiquetas))))
    return 0


def comando_analizar(argumentos: argparse.Namespace, configuracion: Configuracion) -> int:
    """Procesa un texto suelto sin guardarlo: útil para probar el modelo y ajustar los prompts."""
    procesador = crear_procesador(configuracion)
    resultado = procesador.procesar_derivacion(Derivacion(id="analisis", texto=argumentos.texto))
    print(json.dumps({
        "extractor": resultado.extractor,
        "texto_clinico": resultado.texto_clinico,
        "extraccion": resultado.extraccion.model_dump(mode="json"),
        "decision": resultado.decision.model_dump(mode="json"),
        "explicacion": resultado.explicacion,
    }, ensure_ascii=False, indent=2))
    return 0


def comando_evaluar_calidad(argumentos: argparse.Namespace, configuracion: Configuracion) -> int:
    """Corre los conjuntos dorado y de robustez (y el verificador, si hay agentes), guarda el
    informe y devuelve 1 si no cumple los criterios de aprobación (útil en integración continua)."""
    dorado = leer_conjunto_dorado(configuracion.ruta_conjunto_dorado)
    robustez = leer_conjunto_robustez(configuracion.ruta_conjunto_robustez)
    if configuracion.extractor == "lexico":
        informe = evaluar_calidad(crear_procesador_de_evaluacion(configuracion), dorado, robustez)
    else:
        # Un solo modelo para el verificador y los agentes, así el avance cuenta todas las llamadas
        casos_del_verificador = casos_para_verificador(dorado)
        llamadas_previstas = len(casos_del_verificador) + AGENTES_POR_TEXTO * len(dorado + robustez)
        modelo = crear_modelo_con_avance(configuracion, llamadas_previstas)
        _avisar_como_retomar(configuracion, llamadas_previstas)

        print("1/2 · Verificador con errores sembrados", file=sys.stderr)
        medidas_del_verificador = evaluar_verificador(
            crear_verificador(modelo), dorado, configuracion.derivaciones_en_paralelo)
        print("2/2 · Conjuntos dorado y de robustez", file=sys.stderr)
        informe = evaluar_calidad(crear_procesador_de_evaluacion(configuracion, modelo), dorado, robustez,
                                  medidas_del_verificador)
        print(modelo.resumen(), file=sys.stderr)

    ruta_markdown, _ = guardar_informe(configuracion.carpeta_evaluaciones, informe)
    print(a_markdown(informe))
    print(f"Informe guardado en {ruta_markdown} (y .json)")
    return 0 if informe.aprobado else 1


AGENTES_POR_TEXTO = 3   # extractor, verificador y lector independiente (sin contar reintentos)


def _avisar_como_retomar(configuracion: Configuracion, llamadas_previstas: int) -> None:
    if configuracion.modo_cache_llm == "grabar":
        aviso = (f"Cada respuesta se guarda en {configuracion.carpeta_cache_llm} apenas llega. Si la corrida se "
                 "corta (Ctrl+C, Ollama se cierra), vuelve a correr el mismo comando: retoma desde ahí.")
    else:
        aviso = (f"Atención: con TRIAJE_MODO_CACHE_LLM={configuracion.modo_cache_llm} las respuestas no se "
                 "guardan y una corrida cortada empieza desde cero.")
    print(f"Evaluación con agentes: ~{llamadas_previstas} llamadas a {configuracion.modelo_llm}, "
          f"{configuracion.derivaciones_en_paralelo} a la vez. Avance cada 10 llamadas.\n{aviso}",
          file=sys.stderr)


def comando_comparar_evaluaciones(argumentos: argparse.Namespace, configuracion: Configuracion) -> int:
    if argumentos.informes:
        informes = [leer_informe(ruta) for ruta in argumentos.informes]
    else:
        informes = ultimo_informe_por_extractor(configuracion.carpeta_evaluaciones)
    if not informes:
        print(f"No hay informes en {configuracion.carpeta_evaluaciones}. Corre: triaje evaluar-calidad",
              file=sys.stderr)
        return 1
    print(tabla_comparativa(informes))
    return 0


def comando_revisar_respuestas_grabadas(argumentos: argparse.Namespace, configuracion: Configuracion) -> int:
    """Antes de desplegar: ¿el lote del desafío se responde entero con lo grabado, sin modelo?

    En Vercel, lo que no esté grabado iría al modelo remoto (con costo). Termina con código 1 si
    falta alguna derivación."""
    solo_grabadas = configuracion.model_copy(update={
        "extractor": "agentes", "modo_cache_llm": "solo_reproducir",
        "carpeta_cache_llm": argumentos.carpeta, "modelo_llm": configuracion.modelo_grabado})
    procesador = crear_procesador_de_evaluacion(solo_grabadas)
    derivaciones = leer_derivaciones(solo_grabadas.ruta_derivaciones_demo)
    sin_grabar = []
    for derivacion in derivaciones:
        try:
            procesador.procesar_derivacion(derivacion)
        except RespuestaNoGrabada:
            sin_grabar.append(derivacion.id)

    grabadas = len(derivaciones) - len(sin_grabar)
    print(f"{grabadas} de {len(derivaciones)} derivaciones del desafío se responden con lo grabado "
          f"({solo_grabadas.modelo_grabado}).")
    if sin_grabar:
        print(f"Sin grabar: {', '.join(sin_grabar[:10])}{' …' if len(sin_grabar) > 10 else ''}\n"
              "Graba con Ollama abierto (make procesar-agentes) y vuelve a preparar el despliegue.")
        return 1
    return 0


MAXIMO_PROBLEMAS_EN_PANTALLA = 20


def comando_validar_salida(argumentos: argparse.Namespace, configuracion: Configuracion) -> int:
    """Revisa un salida.csv contra el formato del desafío; termina con código 1 si hay problemas."""
    derivaciones = leer_derivaciones(argumentos.entrada) if argumentos.entrada else None
    problemas = revisar_salida(argumentos.salida.read_text(encoding="utf-8"), derivaciones)
    if not problemas:
        filas = len(argumentos.salida.read_text(encoding="utf-8").splitlines()) - 1
        contra = f", y coincide con {argumentos.entrada}" if argumentos.entrada else ""
        print(f"{argumentos.salida}: formato válido ({filas} filas{contra}).")
        return 0
    print(f"{argumentos.salida}: {len(problemas)} problemas de formato:")
    for problema in problemas[:MAXIMO_PROBLEMAS_EN_PANTALLA]:
        print(f"  - {problema}")
    if len(problemas) > MAXIMO_PROBLEMAS_EN_PANTALLA:
        print(f"  … y {len(problemas) - MAXIMO_PROBLEMAS_EN_PANTALLA} más")
    return 1


def crear_analizador() -> argparse.ArgumentParser:
    analizador = argparse.ArgumentParser(prog="triaje", description="Triaje de derivaciones clínicas ficticias.")
    subcomandos = analizador.add_subparsers(dest="comando", required=True)

    aprender = subcomandos.add_parser("aprender-frases-administrativas",
                                      help="Aprende del corpus qué frases son relleno administrativo.")
    aprender.add_argument("derivaciones", type=Path)
    aprender.set_defaults(ejecutar=comando_aprender_frases_administrativas)

    procesar = subcomandos.add_parser("procesar", help="Procesa un CSV de derivaciones y escribe salida.csv.")
    procesar.add_argument("derivaciones", type=Path)
    procesar.add_argument("--salida", type=Path, default=Path("resultados/salida.csv"))
    procesar.set_defaults(ejecutar=comando_procesar)

    evaluar_parser = subcomandos.add_parser("evaluar", help="Compara una ejecución con las etiquetas.")
    evaluar_parser.add_argument("etiquetas", type=Path)
    evaluar_parser.add_argument("--ejecucion", help="Id de la ejecución; por defecto, la última terminada.")
    evaluar_parser.set_defaults(ejecutar=comando_evaluar)

    analizar = subcomandos.add_parser("analizar", help="Analiza un texto suelto sin guardarlo (para probar prompts).")
    analizar.add_argument("texto")
    analizar.set_defaults(ejecutar=comando_analizar)

    calidad = subcomandos.add_parser("evaluar-calidad", help="Evalúa el extractor con los conjuntos de evaluación.")
    calidad.set_defaults(ejecutar=comando_evaluar_calidad)

    comparar = subcomandos.add_parser("comparar-evaluaciones", help="Compara informes de calidad en una tabla.")
    comparar.add_argument("informes", nargs="*", type=Path,
                          help="Informes .json; por defecto, el último de cada extractor.")
    comparar.set_defaults(ejecutar=comando_comparar_evaluaciones)

    validar = subcomandos.add_parser("validar-salida", help="Revisa un salida.csv contra el formato del desafío.")
    validar.add_argument("salida", type=Path)
    validar.add_argument("--entrada", type=Path,
                         help="CSV de derivaciones: comprueba ids, orden y que las citas salgan de esos textos.")
    validar.set_defaults(ejecutar=comando_validar_salida)

    revisar_grabadas = subcomandos.add_parser(
        "revisar-respuestas-grabadas", help="Revisa que el lote del desafío esté grabado (antes de desplegar).")
    revisar_grabadas.add_argument("carpeta", type=Path, help="Carpeta con las respuestas grabadas.")
    revisar_grabadas.set_defaults(ejecutar=comando_revisar_respuestas_grabadas)
    return analizador


def main(argumentos_de_linea: list[str] | None = None) -> int:
    argumentos = crear_analizador().parse_args(argumentos_de_linea)
    configuracion = Configuracion()
    configurar_registros(configuracion.nivel_registro)
    configurar_trazas(configuracion.exportador_trazas)
    try:
        return argumentos.ejecutar(argumentos, configuracion)
    except ServicioNoDisponible as error:
        print(f"\nNo se pudo completar: {error}\n{_como_retomar(configuracion)}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print(f"\nInterrumpido.\n{_como_retomar(configuracion)}", file=sys.stderr)
        return 130   # código convencional de una interrupción con Ctrl+C


def _como_retomar(configuracion: Configuracion) -> str:
    if configuracion.extractor == "agentes" and configuracion.modo_cache_llm == "grabar":
        return (f"Las respuestas del modelo ya recibidas quedaron en {configuracion.carpeta_cache_llm}: "
                "vuelve a correr el mismo comando para continuar desde ahí.")
    return "Vuelve a correr el mismo comando cuando el problema esté resuelto."


if __name__ == "__main__":
    sys.exit(main())
