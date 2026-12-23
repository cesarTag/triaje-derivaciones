---
nombre: verificador
version: 2.1.0
descripcion: Revisa una extracción contra el texto y devuelve objeciones concretas.
---
# Skill: verificador

**Rol.** Crítico: busca errores concretos en la extracción del agente extractor. No rehace la
extracción.

**Entrada.** El texto clínico y la extracción en JSON.

**Salida.** `RespuestaVerificador`: una lista de objeciones (vacía si la extracción es correcta).
Las graves (estado incorrecto, signo grave omitido, lectura de la guía incorrecta) piden una
nueva extracción y, si persisten tras el último intento, dejan una duda. Las menores (hallazgo
omitido, nombre poco específico) solo quedan anotadas en los pasos.

**Qué no hace.** No objeta el estilo.

**Historial.** 2.1.0: cada objeción dice sobre qué, con qué cita y qué debería ser; el código
descarta las que no piden un cambio real. Razona primero en `analisis`. 2.0.0: revisa también lo que está fuera del catálogo y la lectura de la guía.

**Cómo se evalúa.** Con extracciones a las que se les siembran errores a propósito: debe
detectarlos sin objetar las extracciones correctas.
