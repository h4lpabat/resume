import local_ai
import pipeline
from notes import NotaSeccion, ResumenGlobal


def test_overview_of_a_long_document_includes_its_last_section(tmp_path, monkeypatch):
    prompts = []

    def fake_model(model, system_prompt, user_prompt, schema):
        prompts.append(user_prompt)
        if schema is ResumenGlobal:
            return ResumenGlobal(resumen="Resumen", tags=[])
        return NotaSeccion(
            titulo=f"Sección {len(prompts)}.",
            puntos_clave=["idea " * 40] * 4,
            conceptos=[],
            tarjetas=[],
        )

    long_text = "\n".join(["Una frase de contenido."] * 10_000)
    monkeypatch.setattr(local_ai, "_llamar", fake_model)
    monkeypatch.setattr(pipeline, "extract_pages", lambda pdf_path: [long_text])

    pipeline.procesar_pdf(tmp_path / "largo.pdf", "modelo", 3, False, tmp_path, print)

    section_count = len(prompts) - 1
    assert section_count > 50
    assert f"Sección {section_count}." in prompts[-1]
    assert len(prompts[-1]) < 17_000
