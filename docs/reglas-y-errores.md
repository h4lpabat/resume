# Reglas y errores

Qué garantiza el programa, qué significa cada aviso y qué hacer cuando aparece. Para
saber cómo funciona por dentro, consulta [Arquitectura](arquitectura.md).

Las reglas marcadas con † se comprobaron ejecutando el programa, pero no tienen una
prueba automática propia. El resto está cubierto por las pruebas de cada apartado.

## Reglas

### Apuntes

Pruebas: `tests/test_pipeline.py`, `tests/test_app.py` y `tests/test_file_storage.py`.

1. **Un apunte existente se conserva** salvo que elijas «Reemplazarlo». El nuevo se
   guarda como `nombre (2).md`, `nombre (3).md`, etc.
2. **Un apunte incompleto nunca reemplaza a otro**, aunque hayas elegido
   «Reemplazarlo». Se considera incompleto si tiene algún aviso.
3. **Dos PDFs con el mismo nombre no se pisan** al crear apuntes de ambos a la vez.
4. **Un archivo se reemplaza solo cuando el nuevo está completo.** Si falla la
   escritura, el apunte anterior queda intacto.
5. **Detener no deja apuntes a medias.** Los que ya se guardaron se conservan.
6. **El fallo de un PDF no afecta a los demás.** La excepción es que la IA deje de
   estar disponible: entonces se detiene todo.
7. **Si falta algo, se avisa** en la pantalla y dentro del propio apunte.
8. **Si una parte no da contenido, se indica cuál es** y cómo empieza su texto. No
   cuenta como apunte incompleto, porque es normal en portadas o publicidad.
9. **Sin contenido no hay apunte.** Si la IA no obtiene nada útil, se muestra un error
   en lugar de guardar un apunte vacío.

### Copias temporales

Pruebas: `tests/test_temporary_files.py`.

1. **Las copias de los PDFs cargados se borran al cerrar** el programa con `Ctrl+C`. Si
   se cerró de golpe, se borran la próxima vez que se abra.
2. **Nunca se borran las de otra ventana del programa** que siga abierta, ni archivos de
   otros programas.

### Limpieza del PDF

Pruebas: `tests/test_pdf_text.py`.

| Se quita | Cuándo |
|---|---|
| Encabezados y pies de página | El documento tiene 3 páginas o más y la línea aparece en los bordes de al menos el 80 % de ellas |
| Números de página | Están en un borde y avanzan con las páginas; así no se confunden con años u otras cifras |
| Índice | Hay al menos 2 líneas con puntos seguidos y un número de página que existe |
| Bibliografía | Empieza en la segunda mitad y contiene referencias reales; lo que viene después, como un anexo, se conserva |

También se unen las palabras cortadas con guion al final de una línea. Ante la duda, el
texto se conserva: es preferible que sobre una línea a perder contenido.

### Conceptos y tarjetas

Pruebas: `tests/test_notes.py` y `tests/test_views.py`.

1. **Cada concepto aparece una vez**, en la sección donde se menciona primero y con su
   definición más larga.
2. **Las mayúsculas, las tildes y los espacios no cuentan** al comparar conceptos. La
   «ñ» sí: «año» y «ano» son distintos.
3. **Cada pregunta de repaso aparece una vez.** Se comparan sin distinguir mayúsculas.
4. **Todos los apuntes llevan la etiqueta `resumen`** †, además de las que proponga la
   IA.

### Preguntar

Pruebas: `tests/test_document_search.py`, `tests/test_ask_tab.py` y
`tests/test_local_ai.py`.

1. **Solo se busca en la subcarpeta `_limpios`** de la carpeta elegida. Los cambios que
   hagas a mano en un apunte no se tienen en cuenta.
2. **Cada documento se prepara una vez** y solo se repite si cambia.
3. **Siempre se muestran las partes consultadas**, hasta 5, para comprobar la respuesta.
4. **La IA recibe la instrucción de no inventar** y de decir si no encuentra la
   respuesta. Es una instrucción, no una garantía: conviene revisar las fuentes.
5. **La respuesta no puede cargar nada de internet.** Las imágenes, los enlaces y el
   código que escriba la IA se muestran como texto.
6. **Un documento ilegible no impide responder.** Se omite y se indica cuál fue.

## Avisos dentro de un apunte

El apunte se guarda. Los tres primeros aparecen en el recuadro «Apunte incompleto»; el
último, en «Partes sin contenido».

| Aviso | Causa | Qué hacer |
|---|---|---|
| «Falta la parte 2 de 8: la IA no pudo resumirla.» | La IA respondió mal dos veces seguidas | Vuelve a crear el apunte o prueba otro modelo |
| «La página 4 no tiene texto legible…» | Es una foto, un gráfico o una página en blanco | Revisa esa página en el PDF |
| «Falta el resumen general: la IA no pudo escribirlo.» | La IA respondió mal dos veces seguidas | Usa el apunte sin resumen o vuelve a crearlo |
| «La parte 1 de 3 no dio contenido…» | La IA no encontró nada útil en ese fragmento | Búscalo en el PDF por sus primeras palabras y comprueba si falta algo |

## Errores

### Al crear apuntes

| Mensaje | Causa | Qué hacer |
|---|---|---|
| «Carga al menos un PDF para empezar.» | No hay ningún PDF cargado | Carga uno |
| «Elige un modelo en «Más opciones».» | No hay un modelo seleccionado | Elige uno; si la lista está vacía, instala `qwen2.5:14b` |
| «Este PDF no tiene texto que se pueda leer…» | Está escaneado: sus páginas son fotos | Conviértelo antes con un programa de reconocimiento de texto (OCR) |
| «El PDF está protegido con contraseña…» † | Pide una clave para abrirse | Guarda una copia sin contraseña |
| «El PDF está dañado o no es un PDF…» | El archivo está incompleto o es de otro tipo | Descárgalo de nuevo |
| «No se pudo abrir el PDF…» | La copia cargada ya no está disponible | Quítalo de la lista y vuelve a cargarlo |
| «La IA no obtuvo contenido útil de este PDF…» | Ninguna parte produjo ideas, conceptos o tarjetas | Prueba con otro modelo |
| «No se pudo guardar en la carpeta…» | La ruta no es válida, no tienes permiso o el disco está lleno | Revisa la carpeta o elige otra |
| «Detenido antes de terminar. No se guardó.» | Pulsaste «Detener» | Vuelve a crearlo cuando quieras |
| «Ocurrió un error inesperado…» | Un fallo no previsto | El detalle completo queda en la ventana de PowerShell |

### Al preguntar

| Mensaje | Causa | Qué hacer |
|---|---|---|
| «Escribe tu pregunta para empezar.» | La pregunta está vacía | Escribe una |
| «Todavía no hay documentos en esta carpeta.» | La carpeta no tiene textos en `_limpios` | Crea apuntes primero o revisa la carpeta elegida |
| «Falta el modelo que permite buscar en tus documentos…» | `bge-m3` no está instalado | Ejecuta `ollama pull bge-m3` |
| «No hay memoria suficiente para buscar en tus documentos…» | La tarjeta gráfica está ocupada | Cierra otros programas o espera a que terminen los apuntes |
| «La IA tardó demasiado en responder…» | Pasaron 5 minutos sin respuesta | Espera a que termine lo que esté haciendo y repite |
| «La IA no escribió ninguna respuesta…» | La respuesta llegó vacía | Vuelve a preguntar |
| «No pude leer estos documentos y no los usé…» | El texto guardado está dañado o en uso | Vuelve a crear el apunte con la opción «Reemplazarlo» |

### De la IA, en cualquier pestaña

| Mensaje | Causa | Qué hacer |
|---|---|---|
| «La IA está apagada…» | Ollama no está abierto o no responde | Ábrelo y espera unos segundos |
| «Ollama está abierto, pero no tiene modelos…» | No hay ningún modelo que pueda escribir respuestas | Ejecuta `ollama pull qwen2.5:14b` |
| «El modelo «…» no está instalado…» | Se borró después de elegirlo | Elige otro en «Más opciones» |
| «No hay memoria suficiente para el modelo «…»…» | El modelo es demasiado grande para el equipo | Cierra programas o elige uno más pequeño |

## Comportamientos que conviene conocer

Comprobados al escribir este documento †:

- **Borrar un apunte no borra su texto.** «Preguntar» lo seguirá usando hasta que
  borres también el archivo del mismo nombre en `_limpios`.
- **Si falla el guardado del apunte, su texto puede quedar en `_limpios`** y aparecer
  en «Preguntar» aunque no exista el apunte.
- **Un documento ilegible solo se arregla con «Reemplazarlo».** Con «Conservarlo y
  crear otro» se crea una copia nueva y el archivo dañado sigue ahí.
