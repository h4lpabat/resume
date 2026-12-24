# Arquitectura

Cómo está organizado el programa y qué ocurre por dentro en sus dos tareas: crear
apuntes y responder preguntas. Las garantías y los mensajes de error están en
[Reglas y errores](reglas-y-errores.md).

## Vista general

Es una aplicación local para una sola persona. Un único proceso de Python muestra la
página web, lee los PDFs y guarda los archivos. La IA la ejecuta Ollama, un programa
aparte en el mismo equipo.

```mermaid
flowchart TB
    User([Usuario]) --> Browser[Navegador]
    subgraph Computer[Tu computador]
        Browser <--> Interface
        subgraph Program[Programa en Python]
            Interface["Interfaz<br/>app, ask_tab, views, ask_views"]
            Pipeline["Creación de apuntes<br/>pipeline"]
            Search["Búsqueda<br/>document_search"]
            PdfText["Lectura del PDF<br/>pdf_text"]
            Notes["Formato del apunte<br/>notes"]
            LocalAi["Conexión con la IA<br/>local_ai"]
            Storage["Guardado seguro<br/>file_storage"]
        end
        Ollama[(Ollama)]
        Files[(Carpeta de apuntes)]
    end
    Interface --> Pipeline
    Interface --> Search
    Interface --> LocalAi
    Pipeline --> PdfText
    Pipeline --> Notes
    Pipeline --> LocalAi
    Pipeline --> Storage
    Search --> PdfText
    Search --> Storage
    LocalAi <--> Ollama
    Storage --> Files
```

El diagrama muestra las relaciones principales, no cada importación.

| Archivo | Responsabilidad |
|---|---|
| `app.py` | Arma la página, conecta los botones y muestra el estado de la IA |
| `ask_tab.py` | Pestaña «Preguntar»: coordina la preparación, la búsqueda y la respuesta |
| `views.py`, `ask_views.py` | Convierten los datos en HTML y neutralizan cualquier código que venga en el texto |
| `pipeline.py` | Lleva cada PDF de principio a fin, informa del avance y aísla los fallos |
| `pdf_text.py` | Extrae el texto, quita lo que no es contenido y lo divide en partes |
| `local_ai.py` | Contiene las instrucciones para la IA, valida sus respuestas y traduce sus errores |
| `notes.py` | Define la estructura del apunte y lo escribe en el formato de Obsidian |
| `document_search.py` | Prepara los documentos y encuentra las partes relacionadas con una pregunta |
| `temporary_files.py` | Guarda las copias temporales de los PDFs en una carpeta propia y borra las abandonadas |
| `file_storage.py` | Interpreta la carpeta elegida y reemplaza archivos sin dejarlos a medias |

`pipeline.py` no depende de un modelo concreto: recibe cualquier objeto que sepa
resumir una parte y escribir el resumen general. Lo mismo hace la búsqueda con la
función que convierte texto en números. Gracias a eso, las pruebas usan una IA simulada.

## Crear apuntes

```mermaid
sequenceDiagram
    actor User as Usuario
    participant App as Interfaz
    participant Pipeline as pipeline
    participant Pdf as pdf_text
    participant Ai as Ollama
    participant Disk as Carpeta

    User->>App: Carga PDFs y pulsa «Crear apuntes»
    App->>Ai: ¿Está disponible?
    alt Falta el PDF, la IA o el modelo
        App-->>User: Explica qué falta
    else Todo listo
        loop Por cada PDF
            Pipeline->>Disk: Crea la carpeta, si no existe
            Pipeline->>Pdf: Extrae, limpia y divide el texto
            Pdf-->>Pipeline: Partes de hasta 3.000 caracteres
            loop Por cada parte
                Pipeline-->>App: Avance y tiempo restante
                Pipeline->>Ai: Resume esta parte
                Ai-->>Pipeline: Ideas, conceptos y tarjetas
            end
            Pipeline->>Ai: Escribe el resumen general
            Ai-->>Pipeline: Resumen y etiquetas
            Pipeline->>Disk: Guarda el texto extraído y el apunte
            Pipeline-->>App: Documento terminado
            App-->>User: Muestra la vista previa
        end
    end
```

Detalles que el diagrama no muestra:

- **Respuestas con forma fija.** La IA debe responder con una estructura concreta, que
  se valida al recibirla. Si no cumple, se le pide una segunda vez.
- **Resumen general.** No se escribe a partir del PDF completo, sino de las primeras
  ideas de cada parte. El espacio se reparte por igual para que un documento largo no
  pierda sus últimos temas.
- **Errores.** Si falla un documento, se sigue con el siguiente. Si la IA deja de estar
  disponible, se detiene todo, porque los demás fallarían igual.

### Estados de un documento

```mermaid
stateDiagram-v2
    state "En espera" as Waiting
    state "Leyendo el PDF" as Reading
    state "Resumiendo partes" as Summarizing
    state "Escribiendo el resumen general" as Overview
    state "Guardado" as Done
    state "Fallido o detenido" as Failed

    [*] --> Waiting
    Waiting --> Reading
    Reading --> Summarizing
    Summarizing --> Overview
    Overview --> Done
    Waiting --> Failed
    Reading --> Failed
    Summarizing --> Failed
    Overview --> Failed
    Done --> [*]
    Failed --> [*]
```

«Detener» marca como detenidos los documentos sin terminar y conserva los que ya se
guardaron. El apunte se escribe al final, así que uno detenido no deja un archivo a
medias.

## Preguntar

Usa una técnica llamada RAG: primero se buscan las partes de los documentos que tienen
relación con la pregunta y luego la IA responde solo con ellas.

```mermaid
sequenceDiagram
    actor User as Usuario
    participant Tab as ask_tab
    participant Search as document_search
    participant Ai as Ollama
    participant Disk as _limpios

    User->>Tab: Escribe una pregunta
    Tab->>Ai: ¿Está disponible?
    Tab->>Search: Prepara los documentos
    Search->>Disk: Lee la preparación guardada
    loop Por cada documento nuevo o modificado
        Search->>Disk: Lee su texto
        Search->>Ai: Convierte sus partes en números (bge-m3)
        Search-->>Tab: Avance
    end
    Search->>Disk: Guarda la preparación, si cambió
    Tab->>Search: Busca la pregunta
    Search->>Ai: Convierte la pregunta en números (bge-m3)
    Search-->>Tab: Las 5 partes más parecidas
    Tab->>Ai: Pregunta y partes encontradas
    loop Mientras escribe
        Ai-->>Tab: Fragmento de la respuesta
        Tab-->>User: Respuesta en pantalla
    end
    Tab-->>User: Partes que revisó la IA
```

- **Buscar por significado.** Cada parte se convierte en una lista de números que
  representa su significado. Las más parecidas a la pregunta se encuentran comparando
  esas listas (similitud del coseno), aunque no usen las mismas palabras.
- **Partes más cortas.** Aquí son de hasta 1.500 caracteres, la mitad que al resumir,
  porque así se localizan mejor los detalles.
- **Sin base de datos vectorial.** Se comparan todas las partes, una por una. Es
  suficiente para los documentos de una persona; con miles de ellos sería lento.

## Qué se guarda

No hay base de datos. Todo son archivos dentro de la carpeta elegida:

| Archivo | Contenido | Si se borra |
|---|---|---|
| `Tema.md` | El apunte para Obsidian | Se pierde el apunte, pero «Preguntar» sigue usando su texto |
| `_limpios/Tema.md` | Texto extraído del PDF | «Preguntar» deja de conocer ese documento |
| `_limpios/.search_index.json` | Preparación de la búsqueda | Se vuelve a crear en la siguiente pregunta |

La preparación guarda, por cada documento, su tamaño y fecha de modificación, para
saber si cambió, y el texto y los números de cada parte. También anota el modelo de
búsqueda, el tamaño de las partes y la versión del formato: si algo de eso cambia, se
prepara todo de nuevo.

Las copias temporales de los PDFs cargados van aparte, en
`%TEMP%\resumidor-obsidian`. Cada programa abierto bloquea su propia carpeta y el
sistema operativo la libera cuando termina, aunque sea de golpe. Así, al abrirse, el
programa sabe qué carpetas están abandonadas y las borra sin tocar las de otra ventana.

## Límites del diseño

- **Una persona, un equipo.** No tiene usuarios ni contraseñas, y la página solo se
  abre desde el propio computador.
- **Un documento a la vez.** Los PDFs se procesan en orden, para no agotar la memoria
  de la tarjeta gráfica.
- **Sin tiempo máximo al resumir.** Una parte puede tardar minutos en un equipo lento.
  Si Ollama se queda bloqueado, hay que pulsar «Detener». Las preguntas sí tienen un
  límite de 5 minutos sin respuesta.
