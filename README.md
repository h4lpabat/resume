# Resumidor Obsidian

Convierte PDFs de estudio en apuntes con tarjetas de repaso para
[Obsidian](https://obsidian.md), y responde preguntas sobre ellos citando de qué
documento sale la información. La inteligencia artificial funciona en tu propio
computador: no hay que pagar por uso ni enviar los documentos a internet.

> **In English:** a local web app that turns study PDFs into structured Obsidian
> notes with flashcards, and answers questions about them with sources (RAG). It runs
> entirely on your machine with Python, Gradio and Ollama; no cloud API is involved.
> The interface and the generated notes are in Spanish.

![Pestaña «Crear apuntes» con dos PDFs convertidos y la vista previa de un apunte](docs/images/create-notes.png)

## El problema

Quien estudia con muchos PDFs dedica horas a resumirlos, y después le cuesta
encontrar en cuál estaba cada idea. Los asistentes en la nube ayudan, pero obligan a
subir material que puede ser privado o tener derechos de autor.

Este programa hace ese trabajo en el propio equipo y guarda el resultado en archivos
de texto normales, que siguen siendo tuyos aunque dejes de usarlo.

**Para quién es:** estudiantes y personas que se forman por su cuenta con material en
PDF, sobre todo si ya usan Obsidian. Es una herramienta personal, para una sola
persona en su computador; no está pensada para publicarse como servicio.

## Qué hace

**Crear apuntes.** Por cada PDF genera una nota `.md` con:

- un resumen general y etiquetas;
- una sección por cada parte del documento, con sus ideas clave;
- los conceptos importantes, en recuadros desplegables;
- tarjetas de pregunta y respuesta.

Procesa varios PDFs seguidos, muestra el avance de cada uno y se puede detener. Si un
documento falla, continúa con los demás.

**Preguntar.** Busca en los documentos que ya convertiste, escribe una respuesta y
muestra las partes que revisó, para que puedas comprobarla.

![Pestaña «Preguntar» con una respuesta y los documentos consultados](docs/images/ask.png)

Las capturas usan documentos inventados para la demostración. Este es un extracto
recortado del apunte que generó el programa a partir de uno de ellos:

```markdown
## Proceso de Fotosíntesis

- La fotosíntesis transforma la energía de la luz en energía química.
- Se produce en los cloroplastos, que contienen clorofila.

> [!info]- Clorofila
> **Clorofila**: Pigmento que absorbe la luz para la fotosíntesis.

> [!question]- ¿Dónde ocurre la fotosíntesis?
> En los cloroplastos, orgánulos presentes en las células de las hojas.
```

## Cómo funciona

```mermaid
flowchart LR
    PDF[PDF] --> Clean[Extraer y limpiar el texto]
    Clean --> Split[Dividir en partes]
    Split --> Summary[Resumir con IA local]
    Summary --> Note[Apunte .md]
    Clean --> Text[Texto en _limpios]
    Text --> Search[Buscar partes relacionadas]
    Question[Pregunta] --> Search
    Search --> Answer[Respuesta con sus fuentes]
```

El detalle está en [Arquitectura](docs/arquitectura.md) y las garantías del programa, en
[Reglas y errores](docs/reglas-y-errores.md).

### Tecnologías

| Tecnología | Para qué | Por qué |
|---|---|---|
| Python | Todo el programa | Tiene bibliotecas maduras para leer PDFs y trabajar con IA |
| [Ollama](https://ollama.com) | Ejecutar la IA | Funciona sin internet y permite cambiar de modelo sin tocar el código |
| `qwen2.5:14b` | Resumir y responder | Cabe en una tarjeta gráfica de 12 GB |
| `bge-m3` | Buscar por significado | Es multilingüe: entiende preguntas en español |
| [Gradio](https://www.gradio.app) | Interfaz | Permite hacer la página web solo con Python |
| [pypdfium2](https://github.com/pypdfium2-team/pypdfium2) | Leer PDFs | Extrae el texto en su orden de lectura |
| [Pydantic](https://docs.pydantic.dev) | Validar respuestas de la IA | Detecta respuestas incompletas o mal formadas antes de guardarlas |

### Decisiones de diseño

- **Limpiar antes de resumir.** Se quitan encabezados, pies de página, índices y
  bibliografía para que la IA no los confunda con contenido.
- **Partes de 3.000 caracteres como máximo.** Las partes más grandes son más rápidas,
  pero la IA omite conceptos cuando una sola reúne muchos temas.
- **Archivos en lugar de base de datos.** Los apuntes se abren directamente en
  Obsidian. La búsqueda usa un único archivo que se puede borrar, porque se vuelve a
  crear solo.
- **No perder apuntes.** Los archivos se reemplazan solo cuando el nuevo está escrito
  por completo, y un apunte incompleto nunca sustituye a otro.
- **Mostrar las fuentes.** La IA puede equivocarse, así que cada respuesta incluye los
  textos que revisó.

## Requisitos

- Windows. Es el único sistema en el que se ha probado.
- Python 3.11 o superior.
- [Ollama](https://ollama.com) instalado y abierto.
- Para el modelo recomendado (`qwen2.5:14b`, unos 9 GB), una tarjeta gráfica con
  12 GB de memoria. Con menos, usa `qwen2.5:7b`.

## Instalación

En PowerShell:

```powershell
git clone https://github.com/h4lpabat/resume.git
cd resume
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
ollama pull qwen2.5:14b
ollama pull bge-m3
```

`bge-m3` (1,2 GB) solo hace falta para la pestaña **Preguntar**.

## Uso

```powershell
python app.py
```

Se abre una página en el navegador:

1. Comprueba arriba que aparece «La IA está lista». Si no, abre Ollama.
2. Carga uno o varios PDFs.
3. Indica la carpeta donde se guardan; puede ser tu bóveda de Obsidian.
4. Pulsa **Crear apuntes**.
5. Para consultar lo que ya convertiste, abre **Preguntar** y escribe tu pregunta.

La primera pregunta tarda más, porque el programa prepara los documentos. Las
siguientes suelen tardar entre 5 y 30 segundos.

### Configuración

No hay archivos que editar; todo se elige en la página:

| Opción | Valor inicial | Qué cambia |
|---|---|---|
| Carpeta donde se guardan | `salida_obsidian` | Dónde se crean los apuntes y dónde busca «Preguntar» |
| Tarjetas de repaso por tema | 3 | Máximo de tarjetas por cada parte del documento, de 1 a 6 |
| Si el apunte ya existe | Conservarlo y crear otro | El nuevo se guarda como `nombre (2).md`, o reemplaza al anterior |
| Modelo de IA | `qwen2.5:14b`, si está instalado | Uno más grande resume mejor, pero tarda más |
| Enlazar los conceptos entre apuntes | No | Escribe cada concepto como `[[enlace]]` de Obsidian |

### Archivos que crea

```text
salida_obsidian/
├── Tema.md                  # el apunte
└── _limpios/
    ├── Tema.md              # texto extraído del PDF, para comprobar los datos
    └── .search_index.json   # preparación de la búsqueda; se puede borrar
```

## Limitaciones conocidas

- No lee PDFs escaneados (páginas que son una foto), pero avisa cuando los encuentra.
- Ignora imágenes y gráficos; las tablas pueden perder su forma.
- La IA puede equivocarse o copiar errores del original: revisa lo importante.
- «Preguntar» no recuerda las preguntas anteriores: cada una va por separado.
- Si creas apuntes en dos pestañas del navegador a la vez, la segunda espera su turno
  sin avisar.

Si aparece un aviso o un error, consulta
[qué significa y qué hacer](docs/reglas-y-errores.md#errores).

## Privacidad

- La IA se ejecuta en tu equipo y el programa no envía los documentos a internet. Solo
  hace falta conexión para instalarlo y descargar los modelos.
- Mientras funciona, el programa guarda una copia temporal de cada PDF cargado en la
  carpeta temporal de tu usuario (`%TEMP%\gradio`). Se borra al cerrarlo con `Ctrl+C`;
  si se cierra de golpe, puede quedar allí y conviene borrarla a mano.
- Los PDFs, los apuntes y los archivos con claves están excluidos del repositorio
  mediante `.gitignore`.

## Pruebas

```powershell
pip install -r requirements-dev.txt
pytest
```

Las pruebas simulan las respuestas de la IA, así que no necesitan Ollama ni tarjeta
gráfica.

## Licencia

[MIT](LICENSE): puedes usar, modificar y compartir el código si conservas el aviso de
autoría.
