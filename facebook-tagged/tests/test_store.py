import json

import pytest

from fb_tagged_app.store import Metadata, State, StoreError, find_existing


def test_resume_skips_done_and_retries_failed(tmp_path):
    path = tmp_path / "state.json"
    state = State(path)
    state.mark_done("1", "20220612_1.jpg")
    state.mark_failed("2", "sin imagen")

    resumed = State(path)
    assert resumed.pending(["1", "2", "3"]) == ["3", "2"]
    assert resumed.failed["2"]["error"] == "sin imagen"

    resumed.mark_done("2", "sin-fecha_2.jpg")
    final = State(path)
    assert final.failed == {}
    assert final.pending(["1", "2", "3"]) == ["3"]


def test_metadata_written_flag_persists(tmp_path):
    state = State(tmp_path / "state.json")
    state.mark_done("1", "a_1.jpg")
    assert State(state.path).done["1"]["metadatos_escritos"] is False
    state.mark_metadata_written("1")
    assert State(state.path).done["1"]["metadatos_escritos"] is True


def test_corrupt_state_is_not_overwritten(tmp_path):
    path = tmp_path / "state.json"
    path.write_text("{roto", encoding="utf-8")
    with pytest.raises(StoreError):
        State(path)
    assert path.read_text(encoding="utf-8") == "{roto"


def test_metadata_has_one_record_per_fbid(tmp_path):
    path = tmp_path / "out" / "metadata.json"
    metadata = Metadata(path)
    metadata.put({"fbid": "1", "descripcion": "ñ"})
    Metadata(path).put({"fbid": "1", "descripcion": "ó"})
    Metadata(path).put({"fbid": "2", "descripcion": None})
    assert json.loads(path.read_text(encoding="utf-8")) == [
        {"fbid": "1", "descripcion": "ó"}, {"fbid": "2", "descripcion": None}]


def test_find_existing_matches_whole_fbid(tmp_path):
    (tmp_path / "20220612_123.jpg").touch()
    assert find_existing(tmp_path, "123").name == "20220612_123.jpg"
    assert find_existing(tmp_path, "23") is None
