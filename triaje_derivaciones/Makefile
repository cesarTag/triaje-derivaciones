# Atajos para el flujo local. Todos los comandos se corren desde la raíz del proyecto.
# Requiere el entorno virtual activado (ver README).

.PHONY: instalar base-datos migrar frases procesar procesar-agentes evaluar evaluar-calidad evaluar-calidad-agentes comparar-evaluaciones api interfaz-instalar interfaz todo pruebas revisar-estilo preparar-despliegue api-como-en-vercel validar-salida

instalar:
	python -m pip install -e "backend[desarrollo]"

base-datos:
	docker compose -f infra/docker-compose.yml up -d --wait

migrar:
	alembic -c backend/alembic.ini upgrade head

frases:
	triaje aprender-frases-administrativas datos/derivaciones.csv

procesar:
	triaje procesar datos/derivaciones.csv --salida resultados/salida.csv

procesar-agentes:
	TRIAJE_EXTRACTOR=agentes triaje procesar datos/derivaciones.csv --salida resultados/salida_agentes.csv

evaluar:
	triaje evaluar datos/etiquetas.csv

# triaje evaluar-calidad termina con código 1 si no aprueba (para integración continua); aquí solo
# se avisa. Los demás códigos sí son fallas y se propagan (2: servicio no disponible, 130: Ctrl+C).
# Con agentes muestra el avance cada 10 llamadas; si se corta, repetir el comando retoma desde la caché.
EVALUAR_CALIDAD = triaje evaluar-calidad; codigo=$$?; \
	if [ $$codigo -eq 1 ]; then printf "\nLa evaluación no cumple todos los criterios: revisa el informe.\n"; \
	else exit $$codigo; fi

evaluar-calidad:
	TRIAJE_EXTRACTOR=lexico $(EVALUAR_CALIDAD)

evaluar-calidad-agentes:
	TRIAJE_EXTRACTOR=agentes $(EVALUAR_CALIDAD)

comparar-evaluaciones:
	triaje comparar-evaluaciones

# Demo para el cliente: correr "make api" y "make interfaz" en dos terminales y abrir http://localhost:3001
api:
	uvicorn triaje.composicion:crear_api_desde_configuracion --factory --reload --port 8000

interfaz-instalar:
	cd frontend && npm install

# Si falta node_modules (p. ej., tras reemplazar la carpeta con un zip), instala antes de levantar
interfaz:
	cd frontend && (test -d node_modules || npm install) && npm run dev

# Revisa un salida.csv contra el formato del desafío: make validar-salida SALIDA=resultados/salida_agentes.csv
SALIDA ?= resultados/salida.csv
validar-salida:
	triaje validar-salida $(SALIDA) --entrada datos/derivaciones.csv

# Despliegue en Vercel (F5). La función de Python solo incluye backend/: aquí se publican los
# datos que la API lee y se revisa que el lote del desafío esté grabado completo (lo que no esté
# grabado iría al modelo remoto, con costo).
DATOS_PUBLICADOS = backend/datos_publicados

preparar-despliegue:
	rm -rf $(DATOS_PUBLICADOS)
	mkdir -p $(DATOS_PUBLICADOS)/respuestas_llm $(DATOS_PUBLICADOS)/evaluaciones
	cp datos/derivaciones.csv datos/frases_administrativas.txt $(DATOS_PUBLICADOS)/
	-cp datos/respuestas_llm/*.json $(DATOS_PUBLICADOS)/respuestas_llm/
	-cp resultados/evaluaciones/*.json $(DATOS_PUBLICADOS)/evaluaciones/
	triaje revisar-respuestas-grabadas $(DATOS_PUBLICADOS)/respuestas_llm

# La API con la configuración de producción (backend/api_vercel.py), contra la base local
api-como-en-vercel:
	cd backend && uvicorn api_vercel:app --port 8000

todo: base-datos migrar procesar evaluar

pruebas:
	python -m pytest backend/tests

revisar-estilo:
	ruff check backend
