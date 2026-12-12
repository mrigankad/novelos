"""Find and replace: the preview is exact, the write is all or nothing, and undo restores the text."""

import pytest

from server.services import find_replace as fr

ONE = "The orchard slept. Orchards dream.\n\nORCHARD, said the sign. An orchard’s gate."
TWO = "No trees here, but the orchard is near."


@pytest.fixture
def book(client, project):
    pid = project["id"]
    for title, text in (("First", ONE), ("Second", TWO), ("Third", "Nothing to see.")):
        assert client.post(f"/api/projects/{pid}/chapters", json={"title": title, "text": text}).status_code == 201
    return pid


def _find(client, pid, **body):
    r = client.post(f"/api/projects/{pid}/find", json={"query": "orchard", "replacement": "grove", **body})
    assert r.status_code == 200, r.text
    return r.json()


def _picks(found, keep=lambda n, m: True):
    out = [{"id": c["id"], "digest": c["digest"], "starts": [m["start"] for m in c["matches"] if keep(c["number"], m)]}
           for c in found["chapters"]]
    return [p for p in out if p["starts"]]


def _replace(client, pid, picks, **body):
    return client.post(f"/api/projects/{pid}/replace",
                       json={"query": "orchard", "replacement": "grove", "chapters": picks, **body})


def _text(client, pid, n):
    return client.get(f"/api/projects/{pid}/chapters/{n}").json()["text"]


def test_preview_lists_matches_in_context(client, book):
    out = _find(client, book)
    assert (out["total"], out["truncated"]) == (4, False)
    assert [c["number"] for c in out["chapters"]] == [1, 2]
    first = out["chapters"][0]["matches"]
    assert [(m["found"], m["replacement"]) for m in first] == [
        ("orchard", "grove"), ("ORCHARD", "GROVE"), ("orchard", "grove")]  # "Orchards" is another word
    assert first[0]["before"] == "The " and first[0]["after"] == " slept. Orchards dream."


def test_options(client, book):
    assert _find(client, book, whole_word=False)["total"] == 5
    assert _find(client, book, match_case=True)["total"] == 3
    plain = _find(client, book, keep_capitals=False)["chapters"][0]["matches"]
    assert {m["replacement"] for m in plain} == {"grove"}
    assert _find(client, book, query="orchard's")["total"] == 1  # a straight quote finds a curly one
    assert _find(client, book, query=".*")["total"] == 0  # literal, never a pattern
    assert client.post(f"/api/projects/{book}/find", json={"query": ""}).status_code == 422


def test_only_picked_matches_change_and_the_old_text_is_kept(client, book):
    found = _find(client, book)
    r = _replace(client, book, _picks(found, keep=lambda n, m: m["found"] != "ORCHARD"))
    assert r.status_code == 200 and r.json()["replaced"] == 3
    assert _text(client, book, 1) == ONE.replace("The orchard", "The grove").replace("An orchard", "An grove")
    assert _text(client, book, 2) == TWO.replace("orchard", "grove")
    versions = client.get(f"/api/projects/{book}/chapters/1/versions").json()
    assert versions[0]["text"] == ONE and versions[0]["note"] == fr.SNAPSHOT_NOTE


def test_the_replacement_is_written_literally(client, book):
    found = _find(client, book, replacement=r"\1 $& \n")
    assert _replace(client, book, _picks(found), replacement=r"\1 $& \n").status_code == 200
    assert r"the \1 $& \n is near" in _text(client, book, 2)


def test_nothing_is_written_when_any_chapter_changed(client, book):
    picks = _picks(_find(client, book))
    client.patch(f"/api/projects/{book}/chapters/2", json={"text": TWO + " More."})
    r = _replace(client, book, picks)
    assert r.status_code == 409 and "Chapter 2 changed" in r.json()["detail"]
    assert _text(client, book, 1) == ONE
    assert client.get(f"/api/projects/{book}/chapters/1/versions").json() == []


def test_a_save_during_the_write_rolls_everything_back(client, book, monkeypatch):
    picks = _picks(_find(client, book))
    real, calls = fr._write, []

    def second_write_loses(session, ch, text):
        calls.append(ch.number)
        return real(session, ch, text) if len(calls) == 1 else False

    monkeypatch.setattr(fr, "_write", second_write_loses)
    assert _replace(client, book, picks).status_code == 409
    assert (_text(client, book, 1), _text(client, book, 2)) == (ONE, TWO)


def test_undo_restores_every_chapter_once(client, book):
    changes = _replace(client, book, _picks(_find(client, book))).json()["changes"]
    body = {"changes": [{"version_id": c["version_id"], "digest": c["digest"]} for c in changes]}
    r = client.post(f"/api/projects/{book}/replace/undo", json=body)
    assert r.status_code == 200 and r.json() == {"chapters": [1, 2]}
    assert (_text(client, book, 1), _text(client, book, 2)) == (ONE, TWO)
    assert client.post(f"/api/projects/{book}/replace/undo", json=body).status_code == 409


def test_undo_refuses_after_an_edit_and_from_another_book(client, book):
    changes = _replace(client, book, _picks(_find(client, book))).json()["changes"]
    body = {"changes": [{"version_id": c["version_id"], "digest": c["digest"]} for c in changes]}
    other = client.post("/api/projects", json={"title": "Other"}).json()["id"]
    assert client.post(f"/api/projects/{other}/replace/undo", json=body).status_code == 404
    client.patch(f"/api/projects/{book}/chapters/2", json={"text": "Edited since."})
    assert client.post(f"/api/projects/{book}/replace/undo", json=body).status_code == 409
    assert "grove" in _text(client, book, 1)


def test_a_huge_preview_is_cut_and_bad_picks_are_refused(client, book, monkeypatch):
    found = _find(client, book)
    bad = [{**_picks(found)[0], "starts": [1]}]
    assert _replace(client, book, bad).status_code == 422
    monkeypatch.setattr(fr, "MAX_MATCHES", 2)
    out = _find(client, book)
    assert (out["total"], out["truncated"]) == (2, True)
    assert _replace(client, book, _picks(found)).status_code == 422
