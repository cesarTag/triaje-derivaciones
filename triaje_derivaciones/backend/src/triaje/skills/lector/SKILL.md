---
nombre: lector
version: 1.1.0
descripcion: Clasifica la urgencia leyendo el texto con la guía, sin ver la extracción.
---
# Skill: lector

**Rol.** Segunda lectura independiente: clasifica la urgencia directamente con la guía, **sin
ver** la extracción ni la decisión de las reglas. Su valor está en ser independiente.

**Entrada.** Solo el texto clínico.

**Salida.** `RespuestaLector`: motivo breve, cita literal y urgencia.

**Cómo se usa.** Su lectura es una inferencia más: el dominio toma la más alta entre las reglas,
el extractor y el lector. Si estima Urgente con una cita literal, la derivación es Urgente. Si
responde Revisión humana, o si cita algo que no está en el texto, deja una duda.

**Historial.** 1.1.0: clasifica por las definiciones de la guía (sus ejemplos no son una lista
cerrada) y deja Revisión humana solo para textos ambiguos o insuficientes.

**Cómo se evalúa.** Exactitud directa contra las etiquetas, y cuántas urgencias que las reglas
no detectan logra marcar.
