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
    assert (
        '<p class="resp-paragraph">Total estimé : '
        '<strong class="resp-price">330 MAD</strong></p>'
    ) in html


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


def test_render_response_html_styles_notes_in_supported_languages():
    for text in (
        "À noter : certains tarifs restent à confirmer.",
        "Note: some prices still need confirmation.",
        "ملاحظة: يجب تأكيد بعض الأسعار.",
    ):
        html = render_response_html(text)
        assert 'class="resp-notice resp-notice-info"' in html


SAMPLE_TEXT_PLAN = (
    "Voici votre programme de séjour de 3 jours à Mohammedia, établi selon "
    "les lieux disponibles.\n\n"
    "Note concernant le budget : une estimation indicative de 360 MAD est "
    "suggérée à titre purement indicatif.\n\n"
    "Jour 1\n"
    "**Hébergement : **\n"
    "Hotel Sabah (Hôtel) — Un établissement pour vous loger.\n"
    "Adresse : Rue Allal Ben Abdellah, Mohammédia\n"
    "GPS : 33.70431, -7.39271\n"
    "Source : OpenStreetMap\n"
    "**Restauration : **\n"
    "Restaurant Moogly's (Restaurant) — Idéal pour des brunchs. "
    "Horaires : du lundi au dimanche de 08:00 à 20:00.\n"
    "Adresse : Rue Youssef Ibn Tachfine, Mohammédia\n"
    "GPS : 33.70440, -7.39696\n"
    "Source : OpenStreetMap\n"
    "Jour 2\n"
    "**Activité & Lieu touristique : **\n"
    "saada mini park (Parc) — Un espace vert pour se détendre.\n"
    "Adresse : Mohammédia\n"
    "GPS : 33.68225, -7.39309\n"
    "Source : OpenStreetMap\n"
)


def test_render_response_html_turns_text_itinerary_into_trip_cards():
    html = render_response_html(SAMPLE_TEXT_PLAN)

    assert 'class="itinerary-hero"' in html
    assert "Votre séjour à Mohammedia" in html
    assert "≈ 360 MAD · indicatif" in html
    assert 'class="resp-budget-note"' in html
    assert html.count('class="itinerary-day"') == 2
    assert "Jour 1" in html and "Jour 2" in html
    assert "itinerary-slot--stay" in html
    assert "itinerary-slot--food" in html
    assert "itinerary-slot--activity" in html
    assert "Hotel Sabah" in html
    assert "Un établissement pour vous loger." in html
    assert "Horaires : du lundi au dimanche de 08:00 à 20:00." in html
    assert "Idéal pour des brunchs." in html.split("Horaires :")[0]
    assert (
        "https://www.google.com/maps/dir/?api=1&amp;destination="
        "33.70431,-7.39271"
    ) in html
    assert "https://www.openstreetmap.org/?mlat=33.70431&amp;mlon=-7.39271" in html
    assert "Itinéraire" in html


def test_render_response_html_escapes_text_itinerary_content():
    html = render_response_html(
        SAMPLE_TEXT_PLAN.replace("Hotel Sabah", "<script>alert(1)</script>")
    )

    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html


def test_render_response_html_keeps_plain_text_when_day_has_no_slots():
    html = render_response_html("Jour 1\nUne simple journée de repos.")

    assert 'class="resp-trip"' not in html
    assert "Une simple journée de repos." in html


def test_render_response_html_builds_day_nav_and_dedupes_budget_label():
    html = render_response_html(SAMPLE_TEXT_PLAN)

    assert "Note concernant le budget :" not in html
    assert html.count('class="resp-budget-title"') == 1
    assert 'class="itinerary-day-nav"' in html
    assert 'href="#itinerary-day-1"' in html
    assert 'id="itinerary-day-1"' in html
    assert 'href="#itinerary-day-2"' in html
    assert "2 étapes" in html
    assert "1 étape" in html
