"""Punto de entrada de la API en Vercel (servicio "api" de vercel.json).

Vercel importa este archivo y sirve la variable `app`. Aquí se fijan los valores de producción que
no son secretos; una variable definida en el panel de Vercel tiene prioridad sobre estos valores.
En local no se usa: la API se levanta con `make api`.

La función de Vercel solo incluye los archivos de backend/, así que los datos que la API lee se
publican en backend/datos_publicados/ con `make preparar-despliegue`: derivaciones del desafío,
frases administrativas, respuestas grabadas con Gemma en local e informes de evaluación.
"""
import os
import sys
from pathlib import Path

CARPETA_BACKEND = Path(__file__).resolve().parent
DATOS_PUBLICADOS = CARPETA_BACKEND / "datos_publicados"
sys.path.insert(0, str(CARPETA_BACKEND / "src"))   # el paquete triaje, aunque Vercel no lo instale

VALORES_DE_PRODUCCION = {
    # Agentes: lo grabado en local con Gemma vía Ollama; lo nuevo, a Gemma 4 por el AI Gateway de Vercel
    "TRIAJE_EXTRACTOR": "agentes",
    "TRIAJE_MODO_CACHE_LLM": "reproducir_o_consultar",
    "TRIAJE_MODELO_GRABADO": "ollama/gemma4:e4b",
    "TRIAJE_MODELO_LLM": "openai_compatible/google/gemma-4-26b-a4b-it",
    "TRIAJE_URL_API_COMPATIBLE_OPENAI": "https://ai-gateway.vercel.sh/v1",
    # El lote se procesa dentro de la petición: debe caber en los 300 s de una función en Hobby
    "TRIAJE_PROCESAR_EN_SEGUNDO_PLANO": "false",
    "TRIAJE_SEGUNDOS_MAXIMOS_DEL_LOTE": "330",
    "TRIAJE_MAXIMO_DERIVACIONES_POR_LOTE": "200",
    "TRIAJE_DERIVACIONES_EN_PARALELO": "8",
    "TRIAJE_SEGUNDOS_ESPERA_LLM": "60",
    # Datos publicados junto a la función
    "TRIAJE_CARPETA_CACHE_LLM": str(DATOS_PUBLICADOS / "respuestas_llm"),
    "TRIAJE_RUTA_DERIVACIONES_DEMO": str(DATOS_PUBLICADOS / "derivaciones.csv"),
    "TRIAJE_RUTA_FRASES_ADMINISTRATIVAS": str(DATOS_PUBLICADOS / "frases_administrativas.txt"),
    "TRIAJE_CARPETA_EVALUACIONES": str(DATOS_PUBLICADOS / "evaluaciones"),
}
for nombre, valor in VALORES_DE_PRODUCCION.items():
    os.environ.setdefault(nombre, valor)

if not Path(os.environ["TRIAJE_RUTA_FRASES_ADMINISTRATIVAS"]).exists():
    raise RuntimeError(f"Faltan los datos publicados en {DATOS_PUBLICADOS}: "
                       "corre `make preparar-despliegue` y vuelve a desplegar.")

from triaje.composicion import crear_api_desde_configuracion  # noqa: E402  (después de fijar el entorno)

app = crear_api_desde_configuracion()
