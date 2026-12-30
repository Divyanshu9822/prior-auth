from uuid import uuid4

import pytest

from prior_auth.api.uploads import EACH, TOGETHER, Uploads


def test_one_person_cannot_take_every_place() -> None:
    uploads, person = Uploads(), uuid4()
    with uploads.place(person) as first, uploads.place(person) as second:
        assert [first, second] == [True] * EACH
        with uploads.place(person) as third, uploads.place(uuid4()) as other:
            assert [third, other] == [False, True]
    assert not uploads.running


def test_a_full_line_opens_again() -> None:
    uploads = Uploads()
    places = [uploads.place(uuid4()) for _ in range(TOGETHER)]
    assert all(place.__enter__() for place in places)
    with uploads.place(uuid4()) as room:
        assert not room
    for place in places:
        place.__exit__(None, None, None)
    assert not uploads.running


def test_a_failed_upload_gives_its_place_back() -> None:
    uploads = Uploads()
    with pytest.raises(ConnectionResetError), uploads.place(uuid4()):
        raise ConnectionResetError
    assert not uploads.running
