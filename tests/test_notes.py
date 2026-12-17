from notes import Concepto, NotaSeccion, ResumenGlobal, render_obsidian


def render_concepts(*concepts_by_section):
    sections = [
        NotaSeccion(
            titulo=f"Sección {number}",
            puntos_clave=[],
            conceptos=[
                Concepto(termino=term, definicion=definition)
                for term, definition in concepts
            ],
            tarjetas=[],
        )
        for number, concepts in enumerate(concepts_by_section, 1)
    ]
    summary = ResumenGlobal(resumen="Resumen", tags=[])
    return render_obsidian("Nota", "nota.pdf", summary, sections, False)


def test_repeated_concept_appears_once_with_its_most_complete_definition():
    note = render_concepts(
        [("Malware", "Software dañino.")],
        [("Malware", "Software malicioso que daña o accede a sistemas.")],
    )

    assert note.count("> [!info]- Malware") == 1
    assert "Software malicioso que daña o accede a sistemas." in note
    assert "Software dañino." not in note


def test_repeated_concept_stays_in_the_section_that_introduced_it():
    note = render_concepts([("Malware", "Corta.")], [("Malware", "Más larga.")])

    assert note.index("> [!info]- Malware") < note.index("## Sección 2")


def test_concepts_differing_only_in_case_accents_or_spaces_are_the_same():
    note = render_concepts(
        [("Autenticación", "A.")], [(" autenticacion ", "B.")], [("AUTENTICACIÓN", "C.")]
    )

    assert note.count("> [!info]-") == 1


def test_different_concepts_are_all_kept():
    note = render_concepts([("Virus", "A."), ("Gusano", "B.")], [("Troyano", "C.")])

    assert note.count("> [!info]-") == 3


def test_terms_that_differ_in_enye_or_superscripts_are_different_concepts():
    note = render_concepts([("Año", "A."), ("Ano", "B."), ("10²", "C."), ("102", "D.")])

    assert note.count("> [!info]-") == 4


def test_same_term_written_with_decomposed_accents_is_merged():
    note = render_concepts([("Año", "A.")], [("An\u0303o", "B.")])

    assert note.count("> [!info]-") == 1
