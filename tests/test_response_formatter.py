from frontend.components.response_formatter import render_response_html


def test_render_response_html_structures_paragraphs_headings_and_lists():
    html = render_response_html(
        "Voici quelques idées.\n\n"
        "## Lieux à visiter\n"
        "- **Jardin Majorelle** : jardin botanique\n"
        "- Palais Bahia : palais historique\n\n"
        "1. Premier conseil\n"
        "2. Second conseil"
    )

    assert '<p class="resp-paragraph">Voici quelques idées.</p>' in html
    assert '<h4 class="resp-title">Lieux à visiter</h4>' in html
    assert '<ul class="resp-list">' in html
    assert '<strong class="resp-bullet-label">Jardin Majorelle</strong>' in html
    assert '<ol class="resp-list resp-list-numbered">' in html


def test_render_response_html_formats_trip_days_as_cards():
    html = render_response_html(
        "Programme indicatif de 3 jour(s) à Marrakech :\n"
        "Jour 1 : lieux: Jardin Majorelle, Palais Bahia | restaurant: Chez Ali\n"
        "Jour 2 : lieux: Musée de Marrakech | hébergement: Riad Yasmine\n\n"
        "Total estimé : 330 MAD"
    )

    assert '<h4 class="resp-title">Programme indicatif de 3 jour(s) à Marrakech</h4>' in html
    assert html.count('class="resp-day-card"') == 2
    assert '<span class="resp-day-badge">Jour 1</span>' in html
    assert '<span class="resp-place">Jardin Majorelle</span>' in html
    assert '<span class="resp-place">Palais Bahia</span>' in html
    assert "Restaurant" in html
    assert '<p class="resp-paragraph">Total estimé : 330 MAD</p>' in html


def test_render_response_html_escapes_html_and_blocks_unsafe_links():
    html = render_response_html(
        "<script>alert(1)</script>\n"
        "[lien sûr](https://example.com/page)\n"
        "[lien dangereux](javascript:alert(1))"
    )

    assert "<script>" not in html
    assert "&lt;script&gt;" in html
    assert 'href="https://example.com/page"' in html
    assert "javascript:" not in html


def test_render_response_html_handles_empty_text():
    assert render_response_html("") == ""
    assert render_response_html("   \n\n  ") == ""
