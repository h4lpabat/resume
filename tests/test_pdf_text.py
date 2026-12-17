import pypdfium2
import pytest

from pdf_factory import write_pdf
from pdf_text import clean_pages, extract_pages, split_text


# ---------------------------------------------------------------- extraction
def test_extract_pages_keeps_reading_order_in_widely_spaced_lines(tmp_path):
    justified_lines = [
        (50, 700, "redes"), (200, 700, "para"), (350, 700, "causar"),
        (50, 685, "comprometer"), (200, 685, "la"), (350, 685, "integridad"),
    ]
    pdf_path = write_pdf(tmp_path / "justified.pdf", [justified_lines])

    words = " ".join(extract_pages(pdf_path)).split()

    assert words == ["redes", "para", "causar", "comprometer", "la", "integridad"]


def test_extract_pages_returns_one_text_per_page(tmp_path):
    pdf_path = write_pdf(
        tmp_path / "two.pdf", [[(50, 700, "primera")], [(50, 700, "segunda")]]
    )

    assert [page.strip() for page in extract_pages(pdf_path)] == ["primera", "segunda"]


def test_extract_pages_accepts_non_ascii_file_names(tmp_path):
    pdf_path = write_pdf(tmp_path / "gestión año.pdf", [[(50, 700, "texto")]])

    assert [page.strip() for page in extract_pages(pdf_path)] == ["texto"]


# ------------------------------------------------------------------ cleaning
LONG_FOOTER = (
    "Nota preparada por la institución. Su difusión, reproducción o uso total o "
    "parcial queda prohibida sin autorización previa."
)


def test_clean_pages_removes_footer_longer_than_ninety_characters():
    pages = [f"Contenido {topic}.\n{LONG_FOOTER}" for topic in "ABCD"]

    assert clean_pages(pages) == (
        "Contenido A.\nContenido B.\nContenido C.\nContenido D."
    )


def test_clean_pages_removes_header_missing_from_the_cover():
    pages = ["Portada"] + [f"Mi Universidad\nContenido {topic}." for topic in "ABCDE"]

    assert "Mi Universidad" not in clean_pages(pages)


def test_clean_pages_keeps_subtitles_repeated_inside_the_content():
    pages = [f"Tema {topic}.\nVentajas:\nEs útil {topic}." for topic in "ABCD"] + [
        f"Desarrollo {topic}." for topic in "EFGH"
    ]

    assert clean_pages(pages).count("Ventajas:") == 4


def test_clean_pages_removes_page_numbers_at_the_edges():
    pages = ["1\nContenido A.", "Contenido B.\nPágina 2 de 3", "Contenido C.\n3"]

    assert clean_pages(pages) == "Contenido A.\nContenido B.\nContenido C."


def test_clean_pages_keeps_standalone_years_inside_the_content():
    assert clean_pages(["Resultados\n2024\nAumentaron."]) == (
        "Resultados\n2024\nAumentaron."
    )


def test_clean_pages_removes_table_of_contents_entries():
    contents_page = "Índice\n2.3 Troyanos.............. 2\n2.4 Spyware ........ 3"

    assert clean_pages([contents_page, "Texto...", "Fin."]) == "Índice\nTexto...\nFin."


def test_clean_pages_keeps_dotted_lines_that_are_not_contents_entries():
    price_list = "Precio unitario ........ 100\nEnvío ........ 20"

    assert clean_pages([price_list]) == price_list


def test_clean_pages_joins_words_hyphenated_at_line_breaks():
    assert clean_pages(["seguri-\ndad y ingenie\ufffería"]) == "seguridad y ingeniería"


@pytest.mark.parametrize(
    "heading",
    ["6 Referencias", "Bibliografía", "REFERENCIAS BIBLIOGRÁFICAS", "7. Bibliografía:"],
)
def test_clean_pages_removes_the_final_bibliography(heading):
    pages = ["Tema uno.\nTema dos.\nTema tres.", f"{heading}\n[1] Autor, Libro, 1997."]

    assert clean_pages(pages) == "Tema uno.\nTema dos.\nTema tres."


@pytest.mark.parametrize(
    "next_section",
    ["Anexo A", "7 Caso práctico", "8 Caso práctico", "Conclusiones", "Unidad 4. Redes"],
)
def test_clean_pages_keeps_sections_that_follow_the_bibliography(next_section):
    pages = [
        "Tema uno.\nTema dos.\nTema tres.\nTema cuatro.",
        f"6 Referencias\n[1] Autor, Libro.\n{next_section}\nContenido final.",
    ]

    cleaned = clean_pages(pages)

    assert "Autor" not in cleaned
    assert cleaned.endswith(f"{next_section}\nContenido final.")


def test_clean_pages_keeps_content_after_an_early_references_heading():
    pages = ["Referencias\nEsta norma importa.\nTema uno.\nTema dos.\nTema tres."]

    assert "Tema tres." in clean_pages(pages)


def test_clean_pages_keeps_long_content_that_follows_the_last_reference():
    following_lines = [f"Contenido sin título {number}." for number in range(20)]
    page = ["Tema."] * 25 + ["Referencias", "[1] Autor, Libro, 1997.", *following_lines]

    assert clean_pages(["\n".join(page)]).endswith("\n".join(following_lines))


@pytest.mark.parametrize(
    "lines",
    [
        "referencias:\n[1] Es la primera forma de citar.",  # wrapped sentence
        "Referencias\nSon enlaces entre tablas.\nCada una apunta a una clave.",
    ],
)
def test_clean_pages_keeps_text_that_only_looks_like_a_bibliography(lines):
    text = f"Tema uno.\nTema dos.\nTema tres.\nTema cuatro.\n{lines}"

    assert clean_pages([text]) == text


def test_clean_pages_keeps_repeated_lines_in_the_middle_of_short_pages():
    pages = [f"Activo {n}\nRiesgo alto\nRequiere cifrado\nFin {n}" for n in "ABCD"]

    assert clean_pages(pages) == "\n".join(pages)


def test_clean_pages_keeps_content_equal_to_the_header():
    pages = [f"Gestión de riesgos\nTexto {topic}." for topic in "ABCD"]
    pages[1] += "\nGestión de riesgos\nEs un proceso continuo."

    assert clean_pages(pages).count("Gestión de riesgos") == 1


def test_clean_pages_removes_footers_placed_next_to_page_numbers():
    pages = [f"Contenido {t}.\nMi Universidad\n{n}" for n, t in enumerate("ABCD", 1)]

    assert clean_pages(pages) == "Contenido A.\nContenido B.\nContenido C.\nContenido D."


def test_clean_pages_removes_page_numbers_that_do_not_start_at_one():
    pages = ["Portada", "Contenido B.\n14", "Contenido C.\n15", "Contenido D.\n16"]

    assert clean_pages(pages) == "Portada\nContenido B.\nContenido C.\nContenido D."


def test_clean_pages_keeps_figures_at_the_edges_of_a_page():
    pages = ["La norma se aprobó en\n2016", "350\nempleados participaron.", "Fin."]

    assert clean_pages(pages) == "\n".join(pages)


@pytest.mark.parametrize(
    ("broken", "expected"),
    [("2019-\n2024", "2019-\n2024"), ("2019\ufffe2024", "2019-2024"),
     ("Single Sign\ufffeOn", "Single Sign-On")],
)
def test_clean_pages_does_not_merge_numbers_or_compound_names(broken, expected):
    assert clean_pages([broken]) == expected


# ----------------------------------------------------------------- splitting
def test_split_text_limits_text_without_blank_lines():
    text = "\n".join(f"Frase número {number}." for number in range(100))

    chunks = split_text(text, max_chars=300)

    assert max(map(len, chunks)) <= 300
    assert "\n".join(chunks) == text


def test_split_text_limits_a_single_huge_line():
    chunks = split_text("x" * 1000, max_chars=300)

    assert max(map(len, chunks)) <= 300
    assert "".join(chunks) == "x" * 1000


def test_split_text_prefers_to_cut_before_a_numbered_heading():
    text = "\n".join(["Uno dos tres."] * 5 + ["2.1 Troyanos"] + ["Cuatro cinco."] * 5)

    assert split_text(text, max_chars=120)[1].startswith("2.1 Troyanos")


def test_split_text_does_not_cut_in_the_middle_of_a_sentence():
    text = "Primera frase completa.\nSegunda frase que\ncontinúa en otra línea."

    assert split_text(text, max_chars=50) == [
        "Primera frase completa.",
        "Segunda frase que\ncontinúa en otra línea.",
    ]


def test_split_text_returns_nothing_for_blank_text():
    assert split_text(" \n\n ") == []


def test_split_text_uses_small_chunks_by_default_so_notes_keep_detail():
    text = "\n".join(["Una frase de contenido."] * 400)

    assert max(map(len, split_text(text))) <= 3000


def test_extract_pages_keeps_the_rest_when_one_page_is_damaged(tmp_path):
    pdf_path = write_pdf(
        tmp_path / "damaged.pdf", [[(50, 700, "primera")], [(50, 700, "segunda")]]
    )
    pdf_path.write_bytes(pdf_path.read_bytes().replace(b"6 0 R 8", b"6 0 R 8")
                         .replace(b"[4 0 R 6 0 R]", b"[4 0 R 3 0 R]"))

    assert [page.strip() for page in extract_pages(pdf_path)] == ["primera", ""]


def test_extract_pages_treats_a_text_failure_as_a_page_without_text(tmp_path, monkeypatch):
    def fail(text_page):
        raise pypdfium2.PdfiumError("failed")

    monkeypatch.setattr(pypdfium2.PdfTextPage, "get_text_range", fail)
    pdf_path = write_pdf(tmp_path / "tema.pdf", [[(50, 700, "texto")]])

    assert extract_pages(pdf_path) == [""]
