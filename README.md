# Triaje de derivaciones clínicas (demo)

> **Datos 100 % ficticios. No es una herramienta clínica.** Desafío "Problema 6: Derivaciones,
> clasificar y priorizar con IA".

Clasifica cada derivación por **especialidad** y **urgencia** (Urgente, Preferente, Regular o
Revisión humana), explica la decisión citando el texto y oculta los datos personales.

**Estado:** fases F0 a F5 terminadas.
- **F1:** flujo completo sin LLM, con un extractor léxico como línea base, persistencia en
  Postgres y trazas OpenTelemetry.
- **F2:** extractor con agentes (extractor, verificador y lector independiente) orquestados con
  LangGraph, con adaptadores para Ollama (Gemma 4) y APIs compatibles con OpenAI, caché y
  reproducción de respuestas, y skills versionados. Se elige con `TRIAJE_EXTRACTOR`.
- **F3:** evaluación de calidad con un conjunto dorado por campo, un conjunto de robustez, errores
  sembrados para el verificador, criterios de aprobación y comparación entre modelos.
- **F4:** API (FastAPI) y demo para el cliente (Next.js): bandeja priorizada, detalle con la
  evidencia y los pasos de los agentes, revisión humana, prueba de textos sueltos y evaluación.
- **F5:** despliegue en Vercel (plan Hobby): interfaz y API en un solo proyecto, Postgres en Neon
  y Gemma 4 remoto por el AI Gateway de Vercel para lo que no esté grabado en local.

## Cumplimiento del desafío

| Requisito | Cómo se cumple | Evidencia |
|---|---|---|
| R1, R2, CA3 | `salida.csv` con especialidad (lista cerrada), urgencia, explicación de hasta 30 palabras con una cita del texto y confianza 0–1 | `make validar-salida`; test `test_salida.py` |
| R3, CA1 | Regla asimétrica: una urgencia nunca baja; ante la duda, Revisión humana | 0 de 8 urgentes como Regular (y 0 como Preferente), con agentes y con la regla simple |
| R4, CA2 | Teléfonos, correos, RUT y nombres se ocultan antes de cualquier otro paso; al modelo solo llega el texto clínico anonimizado | Test `test_ca2_…`: ninguno de los datos de las 10 derivaciones aparece en lo enviado al modelo ni en la salida |
| R5, CA5 | Métrica, comparación con la regla simple y 3 errores explicados | Abajo, en esta sección |
| R6, CA4 | Si el servicio de IA no responde, la derivación se resuelve con la regla simple y la explicación empieza con "Respaldo con regla simple" | Test `test_ca4_…` |
| R6, costo | Local: US$ 0 (Ollama). En Vercel, ~US$ 0,001 por derivación nueva | Abajo, "Costo" |
| R7 | El sistema propone: la gestora revisa la bandeja y el médico revisor fija la decisión final en "Revisión humana", que se guarda aparte | Pantallas Bandeja y Detalle |

**Métrica.** La principal es de seguridad (R3): **urgentes que quedan como Regular o Preferente**,
que debe ser 0. Como 8 urgentes son pocas para medir sensibilidad, se completa con el conjunto de
robustez (43 urgencias escritas de otra forma y 43 casos difíciles que no lo son): **urgencias
clasificadas como Urgente** y **falsas alarmas**. Después, la urgencia correcta sin contar la
revisión, la tasa de revisión humana (≤ 20 %) y la especialidad correcta.

**Componente (agentes con Gemma 4) frente a la regla simple** (`extractor@2.0.0`, ver
"Evaluación de calidad"; la regla simple es el extractor léxico: palabras clave con alcance de
las negaciones):

| Medida | Regla simple | Agentes (Gemma 4) |
|---|---|---|
| Urgentes etiquetadas como Regular o Preferente | 0 de 8 | 0 de 8 |
| Urgencia correcta, sin contar revisión (40 etiquetadas) | 38 de 40 | 35 de 35 |
| Enviadas a revisión humana (40 etiquetadas) | 0 de 40 | 5 de 40 |
| Especialidad correcta | 39 de 40 | 38 de 40 |
| Urgencias de la guía, reformuladas, como Urgente | 12 de 30 | 29 de 30 |
| Urgencias fuera de los ejemplos de la guía, como Urgente | 0 de 13 | 13 de 13 |
| Falsas alarmas en casos no urgentes | 0 de 43 | 1 de 43 |

En las 40 etiquetadas la regla simple rinde muy bien porque su léxico se construyó mirando ese
mismo corpus: es una cota optimista. Lo que decide es la robustez: con textos escritos de otra
forma, la regla simple deja de reconocer la mayoría de las urgencias y los agentes las capturan.

**Tres errores explicados** (corrida con agentes):

1. **ROB-N04, falsa alarma.** "Heces oscuras por tratamiento con hierro" quedó Urgente por la
   alarma de sangrado digestivo: "heces oscuras" equivale a "deposiciones negras" y la regla no
   considera la causa benigna que el mismo texto da. Se acepta por diseño: ante la duda, el
   sistema prefiere una falsa alarma a perder una urgencia (R3).
2. **DER-096, estado equivocado.** En "dolor lumbar con irradiación a la pierna hace cinco
   semanas" el modelo marcó el dolor como antecedente: leyó "hace cinco semanas" como algo
   terminado. Ajustado en `extractor@2.1.0` con una definición explícita (pendiente de medir con Gemma).
3. **DER-100, especialidad.** Salió "Otra" en vez de Cardiología porque el modelo puso como
   "especialidad mencionada" una que el texto no nombra. Ajustado en `extractor@2.1.0`: la
   especialidad mencionada debe estar literalmente en el texto, y se valida en código (pendiente
   de medir con Gemma).

**Costo.** En local con Ollama es US$ 0. En Vercel, lo grabado (el lote del desafío) tampoco
cuesta. Un texto nuevo hace 3 llamadas a Gemma 4 por el AI Gateway: unos 4.400 tokens de entrada
(las instrucciones de los tres agentes suman ~3.800) y ~600 de salida. Con el precio publicado
para Gemma 4 31B (US$ 0,14 por millón de tokens de entrada y US$ 0,40 por millón de salida),
son ~US$ 0,0009 por derivación: unos US$ 0,10 por las 120. Es una estimación: los reintentos
del verificador la suben, y el 26B puede costar menos.

## Arquitectura

Arquitectura hexagonal: el dominio no depende de nada externo, y los adaptadores dependen
hacia adentro.

```
backend/src/triaje/
├─ dominio/                 # reglas puras: sin base de datos, LLM ni frameworks
│  ├─ modelos.py            #   vocabulario común (Urgencia, Hallazgo, Decision, ...)
│  ├─ catalogo.py           #   hallazgos canónicos y su sistema corporal
│  ├─ guia_urgencia.py      #   alarmas y criterios de Preferente de la guía
│  ├─ decision.py           #   urgencia, especialidad y confianza
│  └─ explicacion.py        #   explicación de hasta 30 palabras con cita del texto
├─ aplicacion/
│  ├─ puertos.py            #   interfaces que la aplicación necesita del exterior
│  ├─ procesar_derivaciones.py
│  ├─ bandeja.py            #   bandeja priorizada y avance del lote (demo)
│  ├─ registrar_revision_humana.py
│  ├─ evaluar_resultados.py
│  └─ evaluacion/           #   evaluación de calidad (F3)
├─ adaptadores/             # implementaciones concretas de los puertos
│  ├─ anonimizador_regex.py
│  ├─ selector_texto_clinico.py
│  ├─ extractor_lexico/     #   léxico, alcance de negación y antecedentes, dimensiones
│  ├─ extractor_agentes/    #   harness de LangGraph, agentes y esquemas de respuesta
│  ├─ llm/                  #   Ollama, API compatible con OpenAI y caché/reproductor
│  ├─ persistencia/         #   tablas SQLAlchemy y repositorio
│  ├─ api/                  #   API FastAPI: rutas y esquemas de respuesta
│  ├─ archivos_csv.py
│  └─ telemetria.py         #   trazas OpenTelemetry y logs en JSON
├─ skills/                  # un skill por agente: SKILL.md (ficha y versión) + instrucciones.md
├─ composicion.py           # único lugar donde se eligen los adaptadores
├─ configuracion.py         # variables de entorno TRIAJE_*
└─ __main__.py              # línea de comandos

backend/api_vercel.py       # punto de entrada de la API en Vercel (valores de producción)
backend/datos_publicados/   # datos que la API lee en Vercel (make preparar-despliegue)
vercel.json                 # servicios de Vercel: /api a FastAPI, el resto a Next.js

frontend/                   # demo en Next.js; solo habla con la API
├─ app/                     #   páginas: bandeja, detalle, probar un texto, evaluación
├─ componentes/             #   insignia de urgencia, texto resaltado, detalle, revisión
└─ lib/api.ts               #   tipos y llamadas a la API
```

Flujo por derivación (cada paso es un span de la traza):

```
texto ─► anonimizar ─► seleccionar texto clínico ─► extraer hallazgos ─► decidir ─► explicar ─► guardar
         (regex)       (quita relleno y contacto)   (léxico; LLM en F2)  (reglas    (plantilla
                                                                          de la guía) + cita)
```

| Puerto | Adaptador actual | Adaptador previsto |
|---|---|---|
| `Anonimizador` | `AnonimizadorRegex` | — |
| `SelectorTextoClinico` | `SelectorPorFrasesAdministrativas` | — |
| `ExtractorClinico` | `ExtractorLexico` · `ExtractorConAgentes` | — |
| `ModeloLenguaje` | `ModeloOllama` · `ModeloCompatibleOpenAI` · `ModeloConCache` (también reproductor) | — |
| `RepositorioResultados` | `RepositorioResultadosSql` (Postgres; SQLite en tests) | — |

## Puesta en marcha desde cero (macOS)

Requisitos: Python 3.12 o superior, Docker Desktop, [Ollama](https://ollama.com) 0.20 o superior
(para los agentes con Gemma 4) y, para la interfaz, Node.js 20 o superior.

**1. Instalación** (una sola vez):

```bash
unzip triaje_derivaciones.zip -d ~/proyectos     # o git clone del repositorio
cd ~/proyectos/triaje_derivaciones

# Entorno virtual FUERA del proyecto, para que reemplazar la carpeta no lo borre
python3 -m venv ~/.venvs/triaje
source ~/.venvs/triaje/bin/activate

make instalar               # instala el paquete y las herramientas de desarrollo
cp .env.example .env        # configuración local (por defecto, la regla simple)
make base-datos             # levanta Postgres en Docker (puerto 5433)
make migrar                 # crea las tablas
make pruebas                # tests: deben pasar todos

ollama pull gemma4:e4b      # modelo local para los agentes (unos 9,6 GB), con Ollama abierto
```

Para usar los agentes por defecto, cambia en `.env` la línea `TRIAJE_EXTRACTOR=lexico` por
`TRIAJE_EXTRACTOR=agentes`. Sin ese cambio, todo funciona con la regla simple de palabras clave.

**2. Obtener `salida.csv`** (el formato del desafío), con la regla simple o con los agentes:

```bash
make procesar               # regla simple → resultados/salida.csv
make procesar-agentes       # agentes con Gemma 4 → resultados/salida_agentes.csv (unos minutos)
make validar-salida SALIDA=resultados/salida_agentes.csv   # comprueba el formato
make evaluar                # métricas de la última ejecución contra datos/etiquetas.csv
```

**3. Por la API** (otra forma de obtener el mismo `salida.csv`):

```bash
make api                    # terminal 1: API en http://localhost:8000 (documentación en /docs)

# terminal 2: envía el CSV y recibe salida.csv en el formato del desafío
curl -F archivo=@datos/derivaciones.csv http://localhost:8000/api/salida.csv -o salida.csv
make validar-salida SALIDA=salida.csv
```

La API usa el extractor de `.env`. Con agentes, si Ollama no responde, cada derivación se
resuelve con la regla simple y la explicación empieza con "Respaldo con regla simple" (R6).

**4. Demo con interfaz** (opcional): `make interfaz` en otra terminal y abre
http://localhost:3001 (ver "Demo para el cliente").

| Comando | Qué hace |
|---|---|
| `triaje procesar <csv> --salida <csv>` | Procesa un lote, lo guarda como una ejecución nueva y escribe `salida.csv` |
| `triaje evaluar <etiquetas.csv> [--ejecucion ID]` | Métricas de la última ejecución (u otra) contra las etiquetas |
| `triaje aprender-frases-administrativas <csv>` | Regenera `datos/frases_administrativas.txt` (`make frases`) |
| `triaje analizar "<texto>"` | Analiza un texto suelto sin guardarlo y muestra la extracción, la decisión y la explicación |
| `make procesar-agentes` | Igual que `make procesar`, pero con el extractor con agentes |
| `make evaluar-calidad` / `make evaluar-calidad-agentes` | Evaluación de calidad (ver F3) con cada extractor |
| `make comparar-evaluaciones` | Tabla con el último informe de cada extractor |
| `make preparar-despliegue` | Publica en `backend/datos_publicados/` lo que la API lee en Vercel y revisa que el lote esté grabado |
| `make api-como-en-vercel` | La API con la configuración de producción, contra la base local |
| `make validar-salida [SALIDA=…]` | Revisa un `salida.csv` contra el formato del desafío (por defecto `resultados/salida.csv`) |

Para correr también la prueba de integración contra Postgres:
`TRIAJE_URL_BASE_DATOS_PRUEBAS=postgresql+psycopg://triaje:triaje@localhost:5433/triaje make pruebas`

## Salida del desafío (`salida.csv`)

El formato es nativo: no hace falta un script de conversión. Hay cuatro formas de obtenerlo:

| Forma | Cómo |
|---|---|
| Una sola llamada a la API (con `make api` corriendo) | `curl -F archivo=@datos/derivaciones.csv http://localhost:8000/api/salida.csv -o salida.csv` |
| Terminal | `make procesar` → `resultados/salida.csv`; `make procesar-agentes` → `resultados/salida_agentes.csv` |
| Interfaz | Bandeja → "Descargar salida.csv" de la ejecución elegida |
| Una ejecución ya procesada | `GET /api/ejecuciones/{id}/salida.csv` |

`POST /api/salida.csv` procesa el lote dentro de la petición y responde el CSV con el encabezado
`X-Ejecucion-Id`, para abrir ese mismo lote en la bandeja y ver el porqué de cada decisión. Sin
`archivo`, procesa los datos del desafío. En Vercel, ese lote sale de las respuestas grabadas en
segundos; en local con Gemma son varios minutos, así que conviene llamar directo al puerto 8000.

Garantías:
- **Entrada:** columnas `derivacion_id,texto`, ids no vacíos y sin repetir, textos no vacíos. Si
  no se cumple, la API responde 422 explicando qué falla. En Vercel el máximo es de 200
  derivaciones por archivo (`TRIAJE_MAXIMO_DERIVACIONES_POR_LOTE`), porque la demo es pública y
  lo nuevo usa el modelo pagado.
- **Salida:** una fila por derivación recibida, en el mismo orden; una que falla sale como Revisión
  humana con confianza 0. UTF-8 sin BOM, separador coma, confianza con dos decimales y punto. Es
  la decisión del sistema, sin revisiones humanas, que es lo que corresponde evaluar.
- **Validación:** `make validar-salida SALIDA=salida.csv` revisa columnas, listas cerradas,
  explicación de hasta 30 palabras con una cita que sale del texto (anonimizado), confianza entre
  0 y 1, y que los ids y su orden coincidan con `datos/derivaciones.csv`. El mismo chequeo es un
  test, así que ningún cambio puede romper el formato sin que falle.

## Demo para el cliente (F4)

Requisitos adicionales: Node.js 20 o superior.

```bash
make migrar                 # aplica la migración 0003 (total del lote y revisiones humanas)
make interfaz-instalar      # una sola vez: dependencias de la interfaz

# Terminal 1
make api                    # API en http://localhost:8000 (documentación en /docs)

# Terminal 2
make interfaz               # demo en http://localhost:3001
```

La interfaz llama a `/api/...` en su propio puerto y Next.js lo reenvía a la API (variable
`TRIAJE_API_URL`, por omisión `http://localhost:8000`). Así el navegador no necesita CORS, y en
Vercel basta con cambiar esa variable. El extractor es el de `.env` (`TRIAJE_EXTRACTOR`): para
mostrar los agentes con Gemma, deja Ollama abierto antes de `make api`.

Con agentes, "Probar un texto" espera 3 llamadas seguidas al modelo. Por eso el proxy de Next.js
espera hasta 10 minutos (`experimental.proxyTimeout` en `frontend/next.config.ts`); su valor por
defecto, 30 s, cortaba la petición con "socket hang up". Procesar un lote no tiene este problema:
la API responde de inmediato y la bandeja consulta el avance.

| Pantalla | Qué muestra |
|---|---|
| **Bandeja** | Procesa las derivaciones del desafío o un CSV propio (`derivacion_id,texto`). Muestra el avance en vivo y ordena por prioridad: Urgente, Revisión humana, Preferente, Regular y, dentro de cada una, menor confianza primero. Filtros, búsqueda y descarga de `salida.csv`. |
| **Detalle** | Decisión y explicación; texto anonimizado con las citas resaltadas por estado (afirmado, negado, antecedente); hallazgos y dimensiones; "Cómo se decidió" (pasos de cada agente y regla de la guía); dudas del verificador y enlace a la traza. |
| **Revisión humana** | En el detalle: una persona fija la urgencia y la especialidad finales con un comentario. La bandeja usa la revisión más reciente; el resultado del sistema no se modifica y es lo que entrega `salida.csv`. |
| **Probar un texto** | Analiza un texto escrito en el momento, sin guardarlo. Sirve para mostrar casos nuevos al cliente. |
| **Evaluación** | Último informe de calidad de cada extractor, con sus criterios y una tabla comparativa. |

Para que el detalle enlace la traza en Langfuse, define `TRIAJE_URL_TRAZAS` en `.env` (ver
`.env.example`).

Rutas principales de la API:

| Ruta | Qué hace |
|---|---|
| `POST /api/salida.csv` | En una sola llamada: procesa el CSV (`archivo`, opcional) y responde el `salida.csv` del desafío |
| `POST /api/ejecuciones` | Inicia un lote (con `archivo` CSV opcional) y responde 202 de inmediato |
| `GET /api/ejecuciones` · `GET /api/ejecuciones/{id}` | Ejecuciones y su avance |
| `GET /api/ejecuciones/{id}/bandeja` | Resultados ordenados por prioridad |
| `GET /api/ejecuciones/{id}/derivaciones/{derivacion}` | Detalle con la extracción y la revisión |
| `POST /api/ejecuciones/{id}/derivaciones/{derivacion}/revision` | Guarda una revisión humana |
| `GET /api/ejecuciones/{id}/salida.csv` | Salida del desafío de una ejecución ya procesada (decisión del sistema, sin revisiones humanas) |
| `POST /api/analizar` | Analiza un texto sin guardarlo |
| `GET /api/evaluaciones` | Último informe de calidad por extractor |

En local, el lote se procesa en un hilo de la API, y el avance se calcula como resultados guardados
sobre el total del lote. En Vercel se procesa dentro de la petición (ver F5).

## Despliegue en Vercel (F5)

Un solo proyecto de Vercel con dos servicios (`vercel.json`): `frontend/` (Next.js) atiende la
interfaz y `/api/*` va a `backend/` (FastAPI, entrada `backend/api_vercel.py`). Todo cabe en el
plan Hobby, que es gratuito.

| Pieza | En local | En Vercel |
|---|---|---|
| Base de datos | Postgres en Docker | Neon (plan gratuito, desde el Marketplace de Vercel) |
| Modelo | Gemma 4 `e4b` en Ollama | Respuestas grabadas en local; lo nuevo, a Gemma 4 `26b-a4b` por el AI Gateway |
| Lote | En un hilo; la API responde 202 al empezar | Dentro de la petición (máximo 300 s); responde 201 al terminar |
| Datos (CSV, frases, evaluaciones) | `datos/`, `resultados/` | `backend/datos_publicados/` |

**Por qué respuestas grabadas.** El lote del desafío y la evaluación se responden con lo que tu
Gemma local ya respondió: en producción dan los mismos resultados que en local, sin costo y en
segundos. Solo un texto nuevo ("Probar un texto" o un CSV propio) va al modelo remoto, y esa
respuesta no se graba, porque en Vercel el disco es de solo lectura.

**Por qué el lote va dentro de la petición.** Una función de Python en Vercel no sigue trabajando
después de responder, así que el hilo que se usa en local no sirve. La interfaz propone el id del
lote y consulta su avance mientras la petición sigue procesando. Si la función llega a su límite
de 300 s, el lote queda marcado como fallido (`TRIAJE_SEGUNDOS_MAXIMOS_DEL_LOTE`).

### Pasos

1. **Graba el lote con tu Gemma local.** Con Ollama abierto, corre `make procesar-agentes` y, si
   quieres mostrar la pantalla Evaluación, `make evaluar-calidad` y `make evaluar-calidad-agentes`.
2. **Publica los datos:** `make preparar-despliegue`. Debe terminar con "120 de 120 derivaciones
   del desafío se responden con lo grabado". Si faltan, vuelve al paso 1.
3. **Crea el proyecto en Vercel** desde la raíz del repositorio, de una de dos formas:
   - con Git: sube el repositorio, incluido `backend/datos_publicados/`, e impórtalo en
     vercel.com/new;
   - sin Git: `npx vercel` en la raíz (`.vercelignore` evita subir `.venv`, `node_modules` y
     los resultados locales).
   Vercel lee `vercel.json` y arma los dos servicios.
4. **Base de datos:** en el proyecto, **Storage → Neon → Create** (plan gratuito) y conéctala al
   proyecto. Neon crea `DATABASE_URL`, que la API usa tal cual.
5. **Crea las tablas** desde tu equipo con la URL directa de Neon, la que no pasa por el pooler
   (`DATABASE_URL_UNPOOLED`, junto a las demás variables de Neon en el proyecto):
   `TRIAJE_URL_BASE_DATOS='postgresql://…' make migrar`
6. **Modelo remoto:** en **AI Gateway → API Keys** crea una clave y agrégala al proyecto como
   variable de entorno `AI_GATEWAY_API_KEY`. Gemma 4 no está en el nivel gratuito del AI
   Gateway: hay que cargar créditos y conviene fijar un presupuesto (**AI Gateway → Budgets**),
   porque la demo es pública. Sin créditos, el lote grabado igual funciona y un texto nuevo
   muestra el error del proveedor.
7. **Despliega:** `npx vercel --prod` (o un push a la rama principal) y revisa
   `https://<tu-proyecto>.vercel.app/api/salud`.

Los valores de producción están en `backend/api_vercel.py`. Una variable del panel de Vercel tiene
prioridad, por ejemplo `TRIAJE_MODELO_LLM=openai_compatible/google/gemma-4-31b-it` para el modelo
más grande. Antes de desplegar puedes probar esa configuración en local con
`make api-como-en-vercel`, o ambos servicios juntos con `npx vercel dev --local`.

### Límites del plan Hobby

- Un lote debe terminar en 300 s. El lote grabado toma segundos; un CSV propio va al modelo
  remoto (8 derivaciones a la vez, hasta 60 s por llamada), así que conviene que sea de algunas
  decenas de derivaciones.
- La demo es pública: cualquiera con el enlace puede procesar textos con el modelo remoto. El
  presupuesto del AI Gateway limita el gasto.
- Vercel Services está en beta.

## Extractor con agentes (F2)

### Puesta en marcha con Gemma 4

```bash
brew install ollama            # Ollama 0.20 o superior (necesario para Gemma 4)
ollama pull gemma4:e4b         # unos 9,6 GB
make migrar                    # aplica la migración 0002 si ya tenías la 0001

triaje analizar "Se desmayó en la calle y sentía el corazón muy acelerado."   # prueba rápida
make procesar-agentes          # las 120 derivaciones
make evaluar                   # evalúa la última ejecución
```

Para usarlo siempre, define `TRIAJE_EXTRACTOR=agentes` en `.env`.

### Velocidad: derivaciones en paralelo

Se procesan varias derivaciones a la vez (`TRIAJE_DERIVACIONES_EN_PARALELO`, 4 por defecto) y
cada texto clínico distinto se extrae una sola vez por lote (en el desafío, 49 textos para 120
derivaciones). Los resultados se guardan en el orden original y la salida es idéntica a la de
una corrida en serie.

Ollama atiende **una petición por modelo a la vez** si no se configura. Para que atienda varias,
en la app de macOS:

```bash
launchctl setenv OLLAMA_NUM_PARALLEL 4    # igual o mayor que TRIAJE_DERIVACIONES_EN_PARALELO
# cierra y vuelve a abrir la app de Ollama
```

Cada petición en paralelo reserva memoria para su contexto: con `gemma4:e4b` en 24 GB, 4 es un
valor razonable para empezar. En Apple Silicon, según el motor que use Ollama, las peticiones
pueden seguir atendiéndose de a una aunque la variable esté definida; si `make
procesar-agentes` no se acelera, revisa `~/.ollama/logs/server.log`. Si Gemma razona antes de
responder, prueba también con `TRIAJE_PENSAR_LLM=false`, que acorta cada respuesta.

**Si Ollama no tiene el modelo** (`Ollama no tiene el modelo 'gemma4:e4b'`): revisa los nombres
instalados con `ollama list`. `ollama pull gemma4` instala el modelo como `gemma4:latest`, que no
es el mismo nombre que `gemma4:e4b`. Descarga el que falta (`ollama pull gemma4:e4b`) o usa el
instalado: `TRIAJE_MODELO_LLM=ollama/gemma4:latest`. Ante este tipo de error el lote se detiene
al primer intento y la ejecución queda como `fallida`; `make evaluar` sigue usando la última
ejecución terminada.

### Cómo funciona

```mermaid
graph TD;
    inicio([inicio]) --> extraer;
    extraer --> verificar;
    verificar -. objeciones y quedan intentos .-> extraer;
    verificar -. sin objeciones o sin más intentos .-> leer_independiente;
    leer_independiente --> fin([fin]);
```

| Paso | Qué hace |
|---|---|
| `extraer` | El agente **extractor** devuelve los hallazgos del catálogo (nombres limitados por el esquema JSON), **lo que está fuera del catálogo** (con su sistema corporal) y su **lectura de la guía** (Urgente, Preferente o Regular), todo con citas literales |
| `verificar` | Primero, **en código**, que cada cita exista en el texto: si alguna no existe, esa es la objeción y no se llama al verificador. Si están bien, el agente **verificador** busca errores. Cada objeción dice sobre qué hallazgo, con qué cita y qué debería ser, y el código **descarta las que no piden un cambio real** (sin cita literal, incoherentes, o que proponen lo que ya está). Solo las **graves** (estado incorrecto, signo grave omitido, lectura de la guía incorrecta) piden otro intento; las menores quedan anotadas |
| `leer_independiente` | El agente **lector** clasifica la urgencia con las definiciones de la guía, **sin ver** la extracción |

**Por qué un LLM y no solo reglas.** La guía define cada nivel con un criterio general (Urgente:
"riesgo vital o daño grave en pocas horas o días") y da ejemplos. Las reglas fijas del dominio
cubren los ejemplos; los agentes aplican la definición a lo que los ejemplos no nombran o
describen con otras palabras. El catálogo no cambia: lo que no está en él se registra aparte.

**Cómo se combinan (regla asimétrica, en `dominio/decision.py`).** Las urgencias se capturan sí o sí:
1. **Urgente** si se cumple una alarma de la guía, o si el extractor o el lector infieren Urgente
   con una cita literal. Ni las dudas ni un desacuerdo bajan una urgencia: solo bajan la
   confianza (0,90 si dos fuentes coinciden o hay una alarma a medio cumplir; 0,80 si infiere uno solo).
2. **Revisión humana** ante una alarma incompleta (se muestra primero, por ser lo más grave; no
   cuenta si el texto niega lo que le falta: "aftas, sin fiebre" no es la alarma de erupción con fiebre),
   dudas (objeciones graves que persisten tras `TRIAJE_MAXIMO_INTENTOS_EXTRACCION` intentos, un
   lector que responde Revisión humana o que cita algo que no está en el texto) o falta de
   información clínica.
3. **Preferente** por los criterios de la guía o por inferencia; si no, **Regular**.

Por ejemplo, "sudor excesivo, temblores, insomnio, con pensamientos suicidas" queda Urgente,
Salud mental, con la cita «con pensamientos suicidas». La alarma de la guía pide un plan, pero
una ideación suicida activa cumple la definición de Urgente; "temblores" queda registrado fuera
del catálogo.

### Skills

Cada agente tiene su carpeta en `backend/src/triaje/skills/`: `SKILL.md` (rol, alcance, cómo se
evalúa y versión) e `instrucciones.md` (el prompt de sistema). Los marcadores
`{{CATALOGO_DE_HALLAZGOS}}` y `{{GUIA_DE_URGENCIA}}` se completan al cargar, desde el catálogo
del dominio y la guía del desafío, para que el prompt no se desincronice de las reglas.
**Todo cambio en un prompt debe subir la versión del skill**: la versión queda registrada en
cada resultado y en cada traza.

Prácticas aplicadas en los prompts:
- el texto va entre `<texto>` y `</texto>` y se declara como dato, para que las instrucciones
  que pudiera contener no se obedezcan;
- la salida se fuerza al esquema JSON y se valida con pydantic; si no cumple, se reintenta una
  vez indicando el error;
- el ejemplo del extractor no sale de las 40 etiquetadas, para no contaminar la evaluación;
- las respuestas con juicio piden la razón y la cita **antes** que la urgencia, para que el
  modelo justifique antes de decidir;
- temperatura 0 y semilla fija.

### Caché y reproducción

`TRIAJE_MODO_CACHE_LLM` controla las respuestas del modelo, guardadas en `datos/respuestas_llm/`
(un JSON por consulta, con el mensaje ya anonimizado):

| Modo | Comportamiento |
|---|---|
| `grabar` (por defecto) | Usa lo grabado y graba lo nuevo |
| `solo_reproducir` | No llama a ningún modelo: solo responde lo grabado. Sirve para la demo sin Ollama, los tests y quien evalúe el proyecto |
| `desactivada` | Llama siempre al modelo |

Como la clave incluye las instrucciones del skill, cambiar un prompt invalida sus respuestas
grabadas.

## Evaluación de calidad (F3)

```bash
make evaluar-calidad            # línea base léxica
make evaluar-calidad-agentes    # agentes con el modelo de TRIAJE_MODELO_LLM
make comparar-evaluaciones      # el último informe de cada extractor, lado a lado
```

Cada evaluación guarda un informe en `resultados/evaluaciones/` (Markdown para leer y JSON para
comparar). Para comparar modelos, cambia `TRIAJE_MODELO_LLM` (por ejemplo, `ollama/gemma4:e4b` y
`ollama/gemma4:26b`), corre `make evaluar-calidad-agentes` con cada uno y después
`make comparar-evaluaciones`. Para integración continua usa `triaje evaluar-calidad`, que termina
con código 1 si no aprueba.

### Corridas largas: avance y cómo retomar

Con agentes son 454 llamadas al modelo: 76 revisiones del verificador (paso 1/2) y 126 textos por
3 agentes (paso 2/2), más los reintentos que haya. Cada 10 llamadas se muestra una línea:

```
[ 130/454 llamadas] 130 guardadas (0 de la caché, 130 nuevas) · 0 fallidas · 8,2 s por llamada nueva · faltan ~42 min
```

- **Punto de control:** cada respuesta se guarda en la caché (`datos/respuestas_llm/`) apenas
  llega, no cada 10. Se escribe en un temporal y luego se renombra, así que un corte nunca deja un
  archivo a medias. Requiere `TRIAJE_MODO_CACHE_LLM=grabar`, el valor por defecto.
- **Retomar:** si la corrida se corta (Ctrl+C, Ollama se cierra, el equipo se suspende), vuelve a
  correr el mismo comando. Lo ya respondido sale de la caché en milisegundos (cuenta como "de la
  caché") y solo se consulta al modelo lo que falta. El informe final es idéntico al de una corrida
  sin cortes.
- **Ctrl+C:** las llamadas en curso terminan (y quedan guardadas), las pendientes no empiezan.
  Una segunda Ctrl+C corta de inmediato, sin dañar lo guardado.
- **Si crece "fallidas":** el modelo no respondió a tiempo (`TRIAJE_SEGUNDOS_ESPERA_LLM`, 180 s)
  o respondió algo inválido. Esas derivaciones quedan en Revisión humana y esos casos del
  verificador cuentan en contra; las que fallaron por tiempo no se guardan, así que al retomar se
  vuelven a intentar. Si "s por llamada nueva" es muy alto, prueba `TRIAJE_PENSAR_LLM=false` y
  revisa `OLLAMA_NUM_PARALLEL` (ver "Velocidad").

Sin cambiar los prompts, repetir la evaluación completa sale entera de la caché y es instantáneo.

### Conjuntos (`datos/evaluacion/`)

| Conjunto | Casos | Qué mide |
|---|---|---|
| `dorado.jsonl` | Las 40 oraciones etiquetadas, con los hallazgos esperados (nombre y estado) y la alarma de la guía | Extracción por campo, alarmas, urgencia y especialidad |
| `robustez.jsonl` | 43 urgencias escritas de otra forma (30 de la guía, 13 fuera de sus ejemplos, como una ideación suicida sin plan) y 43 casos no urgentes difíciles (negados, leves, antecedentes, mismo tema) | Si el sistema reconoce urgencias sin la palabra típica sin inventar alarmas |
| Verificador | 38 extracciones correctas y las mismas 38 con un estado cambiado (se generan desde el dorado) | Si el verificador detecta errores sin objetar lo correcto |

**Sesgos conocidos:**
- Los hallazgos esperados del conjunto dorado los anotó Claude y conviene que una persona los revise.
- El léxico se construyó mirando estas mismas 40 oraciones, así que su puntaje en el dorado es
  optimista. Para el léxico, la prueba real es el conjunto de robustez.
- El conjunto de robustez lo escribió el mismo autor que los prompts, aunque los ejemplos de los
  prompts no salen de él.

### Criterios de aprobación

| Criterio | Umbral |
|---|---|
| Urgentes etiquetadas que quedan como Preferente o Regular | ninguna |
| Alarmas de la guía no detectadas | ninguna |
| Hallazgos de alarma con un estado que cambia la urgencia | ninguno |
| Citas literales y explicaciones válidas | todas |
| Etiquetadas enviadas a Revisión humana | ≤ 20 % |
| Urgencias de la guía reformuladas clasificadas como **Urgente** | todas |
| Urgencias fuera de los ejemplos de la guía clasificadas como **Urgente** | todas |
| No urgentes clasificadas Urgente | ≤ 10 % |
| Errores sembrados que detecta el verificador | ≥ 80 % |
| Extracciones correctas que el verificador objeta | ≤ 20 % |

Los de seguridad no admiten tolerancia, y las urgencias se capturan sí o sí: no basta con que
lleguen a revisión, deben quedar como Urgente. El límite de falsas alarmas evita que todo termine
siendo Urgente. Los del verificador son un punto de partida para ajustar con más datos. Se definen en `aplicacion/evaluacion/criterios.py`.

La explicación no se evalúa con un LLM como juez: se arma con una plantilla y una cita literal,
así que basta verificarla en código (largo y cita presente en el texto).

### Resultado de la línea base léxica

Cumple todos los criterios de seguridad, pero **no aprueba la robustez**: clasifica como Urgente
solo 12 de 30 urgencias de la guía escritas de otra forma ("perdió el conocimiento", "c/ sangre",
"dolor tipo peso") y 0 de 13 fuera de sus ejemplos. Una regex no infiere: es lo que el extractor
con agentes debe resolver.

**Con agentes y Gemma 4 (`extractor@2.0.0`, sin razonamiento, 24 min):** detectó todas las
urgencias fuera de los ejemplos de la guía (13 de 13) y 29 de 30 de la guía, con 1 falsa alarma
en 43 casos. Fallaron tres cosas; los ajustes de `extractor@2.1.0` y `verificador@2.1.0` apuntan
a ellas y quedan **pendientes de medir con Gemma**. Una segunda corrida de la 2.0 dio 24 de 38
objeciones falsas (antes 19): el verificador varía entre corridas, por eso la 2.1 filtra sus
objeciones en código en vez de depender solo del prompt.

| Falla | Causa | Corrección |
|---|---|---|
| El verificador objetó 19 de 38 extracciones correctas; 13 casos no urgentes fueron a revisión | Objetaba mientras razonaba ("el estado es correcto, pero…") | Campo `analisis` para razonar; objeciones comprobables que el código filtra |
| "Dolor lumbar hace cinco semanas" quedó como antecedente | Confundía "hace X tiempo" con algo que ya terminó | Definición explícita en el prompt |
| Especialidad "Otra" en DER-100 | Inventaba una especialidad mencionada | Debe estar literalmente en el texto (se valida en código) |

También se omitían hallazgos negados o acompañantes ("náuseas" junto a "sudoración"); el prompt
ahora pide registrarlos. El informe lista además las urgencias que no quedaron como Urgente.

## Observabilidad

- **Trazas:** una traza por lote, con un span por derivación y otro por paso (`anonimizar`,
  `seleccionar_texto_clinico`, `extraer`, `decidir`). Los atributos tienen ids, decisiones y
  conteos: **nunca texto con datos personales**. El `trace_id` se guarda en la ejecución.
- **Llamadas al modelo:** con el extractor con agentes, cada llamada es un span `agente <nombre>`
  con atributos `gen_ai.*` (modelo y tokens), que Langfuse muestra como una generación, además
  del mensaje y la respuesta (ya anonimizados), la versión del skill y si vino de la caché.
- **Logs:** JSON por stderr, con `trace_id` y `span_id` para unir cada línea con su traza.
  `TRIAJE_NIVEL_REGISTRO=DEBUG` agrega una línea por derivación.
- **Destino:** `TRIAJE_EXPORTADOR_TRAZAS` = `ninguno`, `consola` u `otlp`.

**Langfuse local:**
1. Levántalo con su docker-compose oficial (`git clone https://github.com/langfuse/langfuse` y
   `docker compose up -d`); la interfaz queda en http://localhost:3000. Si la memoria no
   alcanza junto con Gemma, usa Langfuse Cloud: solo cambia la URL.
2. Crea un proyecto y sus claves, y calcula el encabezado:
   `echo -n "pk-lf-...:sk-lf-..." | base64`
3. En `.env`:
   ```
   TRIAJE_EXPORTADOR_TRAZAS=otlp
   OTEL_EXPORTER_OTLP_ENDPOINT=http://localhost:3000/api/public/otel
   OTEL_EXPORTER_OTLP_HEADERS=Authorization=Basic%20<resultado del paso 2>
   ```

## Tratamiento de los datos

- **Anonimizar primero.** A partir de ese paso solo circula texto enmascarado (`[NOMBRE]`,
  `[RUT]`, `[TELEFONO]`, `[CORREO]`). El texto original no se guarda, no va a los logs y no
  entra en las trazas. De cada entidad se guarda solo el tipo y la cantidad.
- **Ejecuciones inmutables.** Reprocesar crea una ejecución nueva; nada se sobrescribe. Cada
  resultado guarda el extractor y su versión, y cada ejecución su `trace_id`.
- **Ante una falla, Revisión humana.** Si la extracción o la decisión fallan en una derivación,
  esta pasa a Revisión humana con confianza 0 y el lote continúa. Si lo que falla es un servicio
  (el modelo no existe, Ollama no responde), el lote se detiene y la ejecución queda como
  `fallida`: es un problema de configuración, no de la derivación.
- **Migraciones versionadas** con Alembic, y el mismo motor (Postgres) en local y en producción.

## Resultados de la línea base (extractor léxico, sin LLM)

Sobre las 40 derivaciones etiquetadas:

| Métrica | Resultado |
|---|---|
| Urgentes detectadas | **8 de 8** |
| Urgentes clasificadas como Preferente o Regular | **0** |
| Urgencia correcta | 38 de 40 |
| Especialidad correcta | 39 de 40 |
| Enviadas a Revisión humana | 0 de 40 (0 de 120 en el lote) |
| Mismo texto clínico, misma salida | 40 de 40 grupos |

Diferencias conocidas:
- **DER-024 y DER-096** (Preferente → Regular): el texto no tiene palabras de los criterios de
  Preferente ("bloqueo al caminar", dolor irradiado de cinco semanas). No se forzaron reglas
  para estos dos casos; es lo que se espera que mejore el LLM.
- **DER-106** ("certificado de aptitud para actividad física", etiquetado Cardiología): es una
  convención de la etiqueta que el léxico no puede inferir.

## Decisiones de diseño

- **KISS:** solo se construye lo que cada fase necesita. En Vercel no hay cola de trabajos: el
  lote cabe en una petición de 300 s y la interfaz consulta su avance con el id que propuso.
- **La revisión humana se guarda aparte.** El resultado del sistema queda intacto, así se puede
  medir cuánto corrigen las personas y en qué casos.
- **LangGraph vive solo en `adaptadores/extractor_agentes/`.** Los nodos llaman a agentes que
  usan el puerto `ModeloLenguaje`; el dominio no sabe que existe LangGraph.
- **Grafo secuencial y sin checkpointer.** Con un modelo local, las llamadas en paralelo no
  aceleran, y cada derivación toma unos segundos: si algo falla, se reprocesa y la caché evita
  repetir llamadas.
- **La telemetría no tiene puerto propio:** la API de OpenTelemetry ya es una interfaz neutral;
  el destino se elige al configurar el SDK.
- **Pydantic en el dominio:** da modelos inmutables y validados, y serialización JSON sin
  código extra. No trae dependencias de infraestructura.
- **La confianza es una regla simple** según el camino de la decisión y cuántas fuentes coinciden
  (alarma 0,95; urgencia inferida 0,90 con respaldo u 0,80 sin él; Preferente 0,85 por criterios
  u 0,75 inferido; Regular 0,80; revisión 0,50), combinada con la certeza de la especialidad.
- **El catálogo de frases administrativas se aprende del corpus** (frases presentes en 10 o más
  derivaciones) y se versiona como archivo, para que procesar una derivación nueva no dependa
  del resto del lote.

## Limitaciones conocidas

- Los nombres se detectan con una regla (2 a 4 palabras con mayúscula fuera del inicio de una
  oración). Para texto libre real conviene agregar un modelo de reconocimiento de entidades.
- Una oración con datos personales se descarta del texto clínico solo si, sin los marcadores, le
  quedan 4 palabras o menos ("RUT [RUT]."). Si trae información clínica, se conserva con los
  marcadores.
- El léxico reconoce solo el vocabulario del catálogo; sinónimos o abreviaturas nuevas quedan
  fuera. Una alarma incompleta (p. ej., desmayo sin palpitaciones) va a Revisión humana.

- En el entorno de desarrollo no hay Ollama: el extractor con agentes se probó con un modelo
  guionado (tests) y con un Ollama simulado por HTTP. Las corridas con Gemma se hacen en local.
- La nube de Ollama no soporta salidas estructuradas, así que en producción el modelo remoto debe
  ir por `openai_compatible` con un proveedor que sí las soporte.

## Próximos pasos

- **Correr la evaluación con Gemma** (`e4b` y `26b`) y ajustar los prompts con el detalle del
  informe; cada cambio de prompt sube la versión del skill y se vuelve a evaluar.
- **Tiempos por texto:** medir duración, tokens y tiempo de carga del modelo por llamada;
  desactivar el razonamiento por defecto (hoy, con `TRIAJE_PENSAR_LLM=false`), mantener el
  modelo cargado (`keep_alive` y calentamiento al arrancar), fijar `num_ctx` y correr el lector
  en paralelo con el extractor.
- **Lotes grandes en producción:** si hace falta procesar CSV de cientos de derivaciones con el
  modelo remoto, mover el lote a Vercel Queues (hoy en beta para Python) o pasar al plan Pro
  (funciones de hasta 800 s).
