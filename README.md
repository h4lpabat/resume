# Resumidor Obsidian

Convierte PDFs de estudio en apuntes para [Obsidian](https://obsidian.md): resumen
general, ideas clave, conceptos y tarjetas de repaso. La inteligencia artificial
funciona en tu propio equipo mediante [Ollama](https://ollama.com), así que los
documentos no se envían a ningún servicio externo.

## Qué genera

Por cada PDF se crea una nota `.md` con:

- un resumen general y etiquetas;
- una sección por cada parte del documento, con sus ideas clave;
- los conceptos importantes, en recuadros desplegables;
- tarjetas de pregunta y respuesta al final.

También guarda el texto extraído del PDF en la subcarpeta `_limpios`, útil para
comprobar de dónde salió cada dato.

## Requisitos

- Python 3.11 o superior.
- Ollama instalado y abierto.
- Para el modelo recomendado (`qwen2.5:14b`, unos 9 GB), una tarjeta gráfica con
  12 GB de memoria. Con menos, usa `qwen2.5:7b`.

## Instalación (Windows)

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
ollama pull qwen2.5:14b
```

## Uso

```powershell
python app.py
```

Se abre una página en el navegador:

1. Comprueba arriba que aparece «La IA está lista». Si no, abre Ollama.
2. Carga uno o varios PDFs.
3. Indica la carpeta de salida (puede ser tu bóveda de Obsidian).
4. Pulsa **Crear apuntes**. Verás el avance de cada PDF y puedes detenerlo.

Si el apunte ya existe, se conserva y el nuevo se guarda como `nombre (2).md`. También
puedes elegir «Reemplazarlo»; un apunte incompleto nunca reemplaza a otro.

## Límites conocidos

- No lee PDFs escaneados (páginas que son una foto), pero avisa cuando los encuentra.
- Ignora imágenes y gráficos; las tablas pueden perder su forma.
- La IA puede equivocarse o copiar errores del original: revisa lo importante.

## Privacidad

Los PDFs cargados, los apuntes generados y los archivos con claves están excluidos
del repositorio en `.gitignore`.

## Pruebas (para desarrollo)

```powershell
pip install -r requirements-dev.txt
pytest
```
