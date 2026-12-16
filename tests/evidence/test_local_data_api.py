from fastapi.testclient import TestClient

from app import local_data_api
from app.main import app
from services.local_data import InputSource, compare_versions, comparison_report, rank
from evidence_graph.models import digest


class InMemoryGraph:
    def __init__(self):
        self.sources = {}
        self.revisions = {}

    def publish(self, source, title, rows):
        history = self.revisions.setdefault(source.id, [])
        unchanged = bool(history and history[-1]["title"] == title and history[-1]["excerpts"] == rows)
        if not unchanged:
            history.append({"version": len(history) + 1, "title": title, "excerpts": rows, "saved_at": None})
        self.sources[source.id] = (source, title, rows)
        return {"version": len(history), "unchanged": unchanged}

    def source_list(self):
        return [{"id": key, "title": title, "count": len(rows), "version": len(self.revisions[key])}
                for key, (_, title, rows) in self.sources.items()]

    def current_excerpts(self, source_id):
        return [dict(row, source_id=source.id, title=title, url=source.url, label=source.label)
                for source, title, rows in self.sources.values()
                if not source_id or source.id == source_id for row in rows]

    def project_file_states(self, source_id):
        return {key: {"hash": digest([title, rows]), "version": len(self.revisions[key])}
                for key, (_, title, rows) in self.sources.items()
                if key.startswith("file:") and (source_id is None or key == source_id)}

    def history(self, key):
        return list(reversed(self.revisions[key])) if key in self.revisions else None

    def compare(self, key, before, after):
        source = self.sources[key][0]
        return comparison_report({"id": key, "label": source.label, "url": source.url},
                                 self.revisions[key][before-1], self.revisions[key][after-1], [])


def test_search_and_history_reread_the_configured_path(tmp_path, monkeypatch):
    path = tmp_path / "reference.html"
    source = InputSource("file:data/reference.html", path.name, "html", path=path)
    graph = InMemoryGraph()
    monkeypatch.setattr(local_data_api, "configured_inputs", lambda: {source.id: source})
    monkeypatch.setitem(app.dependency_overrides, local_data_api.local_graph, lambda: graph)
    def edit(amount):
        path.write_text(f"<body><h2>Robotics</h2><p>Term fee is INR {amount}.</p>Open weekdays.</body>", encoding="utf8")
    with TestClient(app) as client:
        edit(120)
        client.post("/local-data/ingest", json={"ids": [source.id]}).raise_for_status()
        edit(180)
        params = {"source_id": source.id, "question": "term fee"}
        result = client.get("/local-data/search", params=params).json()
        assert "180" in result["matches"][0]["text"]
        report, = result["file_changes"]
        assert report["added"]["excerpts"][0]["heading"] == "Robotics"
        assert report["removed"]["excerpts"][0]["text"] == "Term fee is INR 120."
        assert (report["before"]["version"], report["after"]["version"]) == (1, 2)
        path.write_text(path.read_text().replace("<p>", '<p class="updated">'), encoding="utf8")
        assert len(client.get("/local-data/versions", params=params).json()["versions"]) == 2
        edit(210)
        assert client.get("/local-data/versions", params=params).json()["versions"][0]["version"] == 3
        path.write_text(path.read_text().replace("Open weekdays.", "Open Saturdays."), encoding="utf8")
        result = client.get("/local-data/search", params={"question": "Saturdays"}).json()
        assert result["file_changes"][0]["added"]["excerpts"][0]["text"] == "Open Saturdays."
        path.write_text("<body><h2>Robotics</h2><p>Open Saturdays.</p><h2>Next intake</h2></body>", encoding="utf8")
        result = client.get("/local-data/search", params=params).json()
        assert result["file_changes"][0]["added"]["excerpts"][0]["text"] == "Next intake"
        path.write_text("", encoding="utf8")
        result = client.get("/local-data/search", params=params).json()
        assert result["matches"] == []
        assert result["file_changes"][0]["removed"]["count"] == 2
        path.unlink()
        assert client.get("/local-data/search", params=params).status_code == 409


def test_configured_import_and_queries_need_no_model(monkeypatch):
    graph = InMemoryGraph()
    monkeypatch.setattr("services.source_answers.explore", lambda *args: ([], [], set()))
    url = "https://example.com/"
    source = InputSource("website", url, "html", url=url, selected=True)
    monkeypatch.setattr(local_data_api, "configured_inputs", lambda: {source.id: source})
    monkeypatch.setattr(local_data_api, "read_input", lambda _: b"""
        <title>GATE 2027</title><h1>GATE 2027</h1>
        <div>Organizing Institute: Indian Institute of Technology Madras</div>
        <h2>Dates</h2><div><div>6 February 2027</div><div>GATE examinations</div></div>
        <script>SECRET_SCRIPT</script>
    """)
    monkeypatch.setitem(app.dependency_overrides, local_data_api.local_graph, lambda: graph)
    with TestClient(app) as client:
        assert client.get("/local-data/sources").json()["configured"][0]["selected"]
        assert client.post("/local-data/ingest", json={"ids": ["https://unconfigured.example/"]}).status_code == 400
        result = client.post("/local-data/ingest", json={"ids": [source.id]}).json()
        assert result["results"][0]["count"] > 0
        organizer = client.get("/local-data/search", params={"question": "Which institute is organizing GATE 2027?"}).json()["matches"][0]
        assert "Technology Madras" in organizer["text"] and organizer["url"] == url
        dates = client.get("/local-data/search", params={"question": "When is the GATE exam?"}).json()["matches"][0]
        assert "6 February 2027" in dates["text"]
        assert client.get("/local-data/search", params={"question": "SECRET_SCRIPT"}).json()["matches"] == []


def test_upload_replaces_source_and_keeps_csv_headers(monkeypatch):
    graph = InMemoryGraph()
    monkeypatch.setitem(app.dependency_overrides, local_data_api.local_graph, lambda: graph)
    headers = {"Content-Type": "application/octet-stream"}
    path = "/local-data/upload?filename=deadlines.csv"
    with TestClient(app) as client:
        assert client.post(path, content=b"bad", headers={"Content-Type": "text/plain"}).status_code == 415
        assert client.post("/local-data/upload?filename=bad.exe", content=b"bad", headers=headers).status_code == 422
        assert client.post(path, content=b"Program,Deadline,Notes\nPhysics,2027-02-09\n", headers=headers).status_code == 200
        results = client.get("/local-data/search", params={"question": "Physics deadline", "source_id": "upload:deadlines.csv"}).json()["matches"]
        assert results[0]["text"] == "Program: Physics | Deadline: 2027-02-09"
        assert client.post(path, content=b"Program,Deadline\nBiology,2027-02-10\n", headers=headers).status_code == 200
        assert client.get("/local-data/search", params={"question": "Physics"}).json()["matches"] == []


def test_import_website_rejects_private_destinations(monkeypatch):
    graph = InMemoryGraph()
    monkeypatch.setitem(app.dependency_overrides, local_data_api.local_graph, lambda: graph)
    with TestClient(app) as client:
        assert client.post("/local-data/website", json={"url": "https://example.com:8080/page"}).status_code == 422
        result = client.post("/local-data/website", json={"url": "https://127.0.0.1/"}).json()
        assert result["results"][0]["error"] == "Only public websites can be imported."
        assert not graph.sources


def test_compare_versions_preserves_changes_and_detects_reordering():
    first = {"heading": "A", "text": "Same passage"}
    prior = {"heading": "B", "text": "Old text"}
    updated = {"heading": "B", "text": "New text"}
    old = {"title": "Old title", "excerpts": [first, prior]}
    new = {"title": "New title", "excerpts": [first, updated]}
    changes = compare_versions(old, new)
    assert changes["added"] == {"count": 1, "excerpts": [updated]}
    assert changes["removed"] == {"count": 1, "excerpts": [prior]}
    assert changes["before_title"] != changes["after_title"]
    assert compare_versions(old, {**old, "excerpts": [prior, first]})["reordered_only"]


def test_comparison_example_distinguishes_changed_stable_and_missing_evidence():
    with TestClient(app) as client:
        result = client.get("/local-data/comparison-example").json()
    assert result["source"]["id"] == "example:library"
    assert result["added"]["count"] == result["removed"]["count"] == 2
    hours, borrowing, parking = result["questions"]
    assert hours["outcome"] == "text_changed"
    assert "10:00 to 16:00" in hours["before"][0]["text"]
    assert "09:00 to 17:00" in hours["after"][0]["text"]
    assert hours["before"][0]["changed"] and hours["after"][0]["changed"]
    assert borrowing["outcome"] == "same_matches"
    assert parking["outcome"] == "no_matches"


def test_question_evidence_separates_reordering_from_changed_text():
    first = {"heading": "", "text": "Open hours for the main room."}
    second = {"heading": "", "text": "Open hours for the study room."}
    source = {"id": "example", "label": "Example", "url": None}
    before = {"version": 1, "title": "Example", "saved_at": None,
              "excerpts": [dict(first, position=1), dict(second, position=2)]}
    after = {**before, "version": 2, "excerpts": [dict(second, position=1), dict(first, position=2)]}
    report = comparison_report(source, before, after, ["open hours"])
    evidence = report["questions"][0]
    assert evidence["outcome"] == "ranking_changed"
    assert not any(quote["changed"] for quote in evidence["before"] + evidence["after"])
