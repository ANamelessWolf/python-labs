import pytest

from fb_tagged_app.links import extract_fbid, is_tagged_link, photo_filename, profile_tab_url


@pytest.mark.parametrize("url, expected", [
    ("https://www.facebook.com/photo/?fbid=123&set=t.9&type=3", "123"),
    ("https://www.facebook.com/photo?fbid=123", "123"),
    ("https://www.facebook.com/photo.php?fbid=456&set=t.9", "456"),
    ("https://m.facebook.com/photo.php?set=t.9&fbid=456", "456"),
    ("/photo/?fbid=789", "789"),
    ("https://www.facebook.com/photo/?fbid=abc", None),
    ("https://www.facebook.com/photo/", None),
    ("https://www.facebook.com/otra/?fbid=1", None),
    ("https://example.com/photo/?fbid=1", None),
    ("https://notfacebook.com/photo/?fbid=1", None),
])
def test_extract_fbid(url, expected):
    assert extract_fbid(url) == expected


@pytest.mark.parametrize("url, expected", [
    ("https://www.facebook.com/photo/?fbid=1&set=t.100", True),
    ("https://www.facebook.com/photo/?fbid=1", True),
    ("https://www.facebook.com/photo/?fbid=1&set=a.55", False),
    ("https://www.facebook.com/photo/?fbid=1&set=pb.100.-22", False),
])
def test_is_tagged_link(url, expected):
    assert is_tagged_link(url) is expected


@pytest.mark.parametrize("profile, expected", [
    ("https://www.facebook.com/ana.perez", "https://www.facebook.com/ana.perez/photos_of"),
    ("facebook.com/ana.perez/", "https://www.facebook.com/ana.perez/photos_of"),
    ("https://m.facebook.com/ana.perez/photos?x=1", "https://www.facebook.com/ana.perez/photos_of"),
    ("https://www.facebook.com/profile.php?id=100", "https://www.facebook.com/profile.php?id=100&sk=photos_of"),
    ("https://www.facebook.com/people/Ana/100/", "https://www.facebook.com/profile.php?id=100&sk=photos_of"),
])
def test_profile_tab_url(profile, expected):
    assert profile_tab_url(profile, "photos_of") == expected


@pytest.mark.parametrize("profile", ["https://www.facebook.com/", "https://example.com/ana",
                                     "https://www.facebook.com/profile.php"])
def test_profile_tab_url_rejects(profile):
    with pytest.raises(ValueError):
        profile_tab_url(profile, "photos_of")


def test_photo_filename():
    assert photo_filename("1", "2022-06-12") == "20220612_1.jpg"
    assert photo_filename("1", "2022-06-12T15:30:00") == "20220612_1.jpg"
    assert photo_filename("1", None) == "sin-fecha_1.jpg"
