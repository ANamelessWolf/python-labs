from datetime import datetime

import pytest

from fb_tagged_app.dates import parse_fb_date

NOW = datetime(2026, 3, 4, 10, 0)  # miercoles


@pytest.mark.parametrize("text, expected", [
    ("12 de junio de 2022", "2022-06-12"),
    ("12 de junio de 2022 a las 15:30", "2022-06-12T15:30:00"),
    ("domingo, 12 de junio de 2022 a las 15:30", "2022-06-12T15:30:00"),
    ("Miércoles, 1 de septiembre de 2010 a la(s) 3:05 p. m.", "2010-09-01T15:05:00"),
    ("1 de enero de 2015 a la 1:07\u202fa.\u00a0m.", "2015-01-01T01:07:00"),
    ("12 jun 2022", "2022-06-12"),
    ("3 de enero", "2026-01-03"),
    ("12 de junio", "2025-06-12"),
    ("29 de febrero", "2024-02-29"),
    ("June 12, 2022", "2022-06-12"),
    ("Sunday, June 12, 2022 at 3:30\u202fPM", "2022-06-12T15:30:00"),
    ("Sunday 12 June 2022 at 15:30", "2022-06-12T15:30:00"),
    ("June 12, 2022 at 12:05 AM", "2022-06-12T00:05:00"),
    ("Mar 12, 2022", "2022-03-12"),
    ("January 3", "2026-01-03"),
    ("Hoy a las 9:15", "2026-03-04T09:15:00"),
    ("Ayer", "2026-03-03"),
    ("Ayer a las 23:10", "2026-03-03T23:10:00"),
    ("Yesterday at 3:30 PM", "2026-03-03T15:30:00"),
    ("Lunes a las 8:00", "2026-03-02T08:00:00"),
    ("Wednesday at 8:00 AM", "2026-02-25T08:00:00"),
    ("5 min", "2026-03-04"),
    ("hace 3 horas", "2026-03-04"),
    ("11h", "2026-03-03"),
    ("Just now", "2026-03-04"),
])
def test_parse(text, expected):
    assert parse_fb_date(text, NOW) == expected


@pytest.mark.parametrize("text", [None, "", "3 d", "2 sem", "1 año", "Ana Pérez", "31 de febrero de 2022",
                                  "12 de foo de 2022", "June 12, 2022 at 25:00", "nos vimos el 12 de junio de 2022"])
def test_not_a_reliable_date(text):
    assert parse_fb_date(text, NOW) is None
