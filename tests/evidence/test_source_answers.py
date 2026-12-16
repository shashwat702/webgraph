import io
import zipfile
from datetime import date
from decimal import Decimal

from services import site_lookup
from services.local_data import comparison_report, extract, upload_input
from services.nse_report import price_request, report_prices
from services.source_answers import answer_question


def uploaded_csv(content):
    source = upload_input("campus.csv")
    title, rows = extract(source, content.encode())
    return [dict(row, source_id=source.id, label=title, title=title, url=None) for row in rows]


def test_maximum_considers_every_row_and_keeps_ties_and_units():
    rows = uploaded_csv("Building,Height (m)\n" + "\n".join(f"Hall {n},{n}" for n in range(12)) + "\nAnnex,11")
    result = answer_question("Which building has the highest height?", rows)
    answer = result["answer"]
    assert "Hall 11, Annex" in answer["text"] and "Height (m): 11" in answer["text"]
    assert "13 matching numeric rows" in answer["text"]
    assert answer["citation"] == result["matches"][0]
    assert "13 matching numeric rows" in answer["check"]
    assert "Annex" not in answer_question("What is the lowest height?", rows)["answer"]["text"]
    assert answer_question("highest salary", rows)["answer"] is None
    assert answer_question("highest height in Mumbai", rows)["answer"] is None


def test_scope_and_incompatible_values():
    rows = uploaded_csv("Building,Fee\nNorth,USD 70\nSouth,EUR 90")
    assert answer_question("highest fee", rows)["answer"] is None
    assert answer_question("What is the fee?", rows)["answer"] is None
    answer = answer_question("What is the fee for South?", rows)["answer"]
    assert answer["text"] == "Fee: EUR 90"


def test_short_prose_returns_value_with_the_original_sentence():
    row = {"source_id": "guide", "title": "Geography", "url": None, "label": "guide.txt",
           "position": 1, "heading": "", "text": "Paris is the capital of France."}
    result = answer_question("What is the capital of France?", [row])
    assert result["answer"]["text"] == "Paris"
    assert result["matches"] == [row]


def test_homepage_to_detail_and_unavailable_navigation_only(monkeypatch):
    root = "https://campus.example/"
    pages = {
        root: b'<title>Campus</title><nav><a href="research">Research fees</a><a href="https://external.example/fee">Fee</a></nav>',
        root + "research": b'<title>Research</title><p>See the research fee schedule below.</p><a href="/fee-table">Fee table</a>',
        root + "fee-table": b'<title>Research fees</title><table><tr><th>Program</th><th>Fee</th></tr>'
                            b'<tr><td>Robotics</td><td>INR 500</td></tr><tr><td>Physics</td><td>INR 950</td></tr></table>',
    }
    visited = []

    def fetch(url, *args, **kwargs):
        assert url.startswith(root)
        visited.append(url)
        if url not in pages:
            raise ValueError("Unavailable")
        return url, "text/html", pages[url]

    monkeypatch.setattr(site_lookup, "fetch_resource", fetch)
    saved = [{"source_id": "campus", "title": "Campus", "label": root, "url": root,
              "heading": "", "position": 1, "text": "Research fees"}]
    result = answer_question("highest fee", saved, "campus")
    assert "Physics" in result["answer"]["text"] and "INR 950" in result["answer"]["text"]
    assert result["answer"]["citation"]["url"] == root + "fee-table"
    assert any("Website documents with readable excerpts in this lookup: 3" in check for check in result["checks"])
    assert root + "research" in visited
    del pages[root + "fee-table"]
    result = answer_question("highest fee", saved, "campus")
    assert result["answer"] is None and result["links"]
    assert result["searched_url"] == root and result["note"]


def test_public_directory_does_not_pick_an_arbitrary_subject(monkeypatch):
    root = "https://campus.example/"
    detail = root + "syllabus"
    docs = '<table>' + ''.join(f'<tr><td><a href="{subject}.pdf">{subject}</a></td></tr>'
                               for subject in ("Physics", "Geology", "Biology")) + '</table>'

    def fetch(url, *args, **kwargs):
        if url == root:
            return url, "text/html", b'<title>Campus</title><p>Campus homepage.</p><a href="/syllabus">Syllabus</a>'
        if url == detail:
            return url, "text/html", ('<title>Campus syllabus</title>' + docs).encode()
        raise ValueError("Unavailable")

    monkeypatch.setattr(site_lookup, "fetch_resource", fetch)
    saved = [dict(position=1, text="Syllabus", heading="", label="Campus", title="Campus", url=root, source_id="x")]
    result = answer_question("what is the campus syllabus?", saved, "x")
    assert result["answer"]["citation"]["url"] == detail
    assert "Physics, Geology, Biology" in result["answer"]["text"]


def test_comparison_highlights_only_inserted_and_replaced_words_even_after_reordering():
    source = {"id": "gate", "label": "Gate", "url": None}
    def version(n, texts):
        return {"version": n, "title": "Guide", "saved_at": None, "excerpts": [
            {"position": i, "heading": "", "text": t} for i, t in enumerate(texts, 1)]}
    old = version(1, ["Mock Test Links Examination Opportunities", "The fee is 120 rupees."])
    new = version(2, ["The fee is 150 rupees.", "Mock Test Links GATE 2027 Paper Schedule Examination Opportunities"])
    result = comparison_report(source, old, new, ["mock test links", "fee"])
    def marked(row):
        return "".join(p["text"] for p in row.get("text_diff", []) if p["changed"]).strip()
    assert marked(result["questions"][0]["after"][0]) == "GATE 2027 Paper Schedule"
    assert marked(result["questions"][0]["before"][0]) == ""
    assert marked(result["questions"][1]["before"][0]) == "120"
    assert marked(result["added"]["excerpts"][0]) == "150"


def test_nse_price_uses_requested_field_date_and_equity_series():
    root = "https://www.nseindia.in/"
    assert price_request(root, "highest stock") == ("ClsPric", True)
    assert price_request(root, "lowest stock opening price") == ("OpnPric", False)
    assert price_request(root, "highest stock by market cap") is None
    assert price_request("https://example.org/", "highest stock") is None
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as archive:
        archive.writestr("report.csv", "TradDt,Sgmt,SctySrs,FinInstrmTp,TckrSymb,FinInstrmNm,ClsPric,HghPric\n"
                         "2026-12-15,CM,EQ,STK,A,Alpha,100,120\n2026-12-15,CM,EQ,STK,B,Beta,95,130\n"
                         "2026-12-15,CM,GB,STK,C,Gamma,300,350\n2026-12-14,CM,EQ,STK,B,Beta,700,710")
    assert report_prices(data.getvalue(), date(2026, 12, 15), "ClsPric", True) == (Decimal(100), [("A", "Alpha")], 2)
    assert report_prices(data.getvalue(), date(2026, 12, 15), "HghPric", True)[1] == [("B", "Beta")]
