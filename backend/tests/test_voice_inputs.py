import pytest

from app.voice_inputs import minutes_or_unknown, rate_or_unknown, yes_or_no


def minutes(value):
    return minutes_or_unknown(value, "length", 5, 720)


@pytest.mark.parametrize("value", [None, "", "  ", "unknown", "Unknown", " UNKNOWN. ", "not known", "don't know", "don’t know", "pata nahi", "पता नहीं", "पता नहीं।", "माहित नाही", "मला माहीत नाही।", "mahit nahi", "०", "null", "None",
                                   "N/A", "undefined", 0, "0", "0.0", False])
def test_words_for_not_known(value):
    assert minutes(value) is None
    assert rate_or_unknown(value) is None
    assert yes_or_no(value) is False


@pytest.mark.parametrize("value, expected", [(90, 90), (90.0, 90), ("90", 90), (" 90 ", 90), ("90.0", 90), ("90 minutes", 90), ("90min", 90), ("about 90 mins", 90),
                                             ("2 hours", 120), ("1.5 hours", 90), ("3 ghante", 180), ("1 hour 30 minutes", 90), ("2h", 120), ("92.4", 93),
                                             ("2 तास", 120), ("२ तास", 120), ("1.5 taas", 90), ("1 तास 30 मिनिटे", 90), ("१ तास आणि ३० मिनिटं", 90), ("45 मिनिट", 45),
                                             ("2 घंटे", 120), ("1 घंटा और 30 मिनट।", 90)])
def test_minutes_in_the_forms_agents_send(value, expected):
    assert minutes(value) == expected


@pytest.mark.parametrize("value", ["soon", "थोडा वेळ", "2-3 hours", "2-3 तास", "18:30", -30, "-30", 3, 721, "15 hours", True, "nan", "inf", [60], {"minutes": 60}])
def test_unusable_minutes_give_a_sentence_to_say(value):
    with pytest.raises(ValueError, match="Ask the caller"):
        minutes(value)


@pytest.mark.parametrize("value, expected", [(200, 200), ("200", 200), ("250.50", 250.5), ("Rs 200", 200), ("Rs. 1,200", 1200), ("₹200", 200), ("200 rupees", 200),
                                             ("200 rupees per hour", 200), ("200/hour", 200), ("₹200/hr", 200),
                                             ("200 रुपये", 200), ("२०० रुपये प्रति तास", 200), ("तासाला 200 रुपये", 200), ("200 रुपये तासाला", 200)])
def test_rates(value, expected):
    assert rate_or_unknown(value) == expected


@pytest.mark.parametrize("value", ["cheap", -5, "100001", "200 to 300"])
def test_unusable_rates(value):
    with pytest.raises(ValueError, match="Ask the caller"):
        rate_or_unknown(value)


def test_only_a_clear_yes_starts_a_run():
    assert all(yes_or_no(value) for value in (True, "true", "True", "yes", "haan", "हाँ", "हो", "होय", "हो।", "hoy", 1, "1"))
    assert not any(yes_or_no(value) for value in (False, "false", "no", "nahi", "नाही", "नको", "nako", "माहित नाही", "", "unknown", None))


@pytest.mark.parametrize("value", ["maybe", "ho", "हो सकता है", "हो नाही", "कदाचित"])
def test_an_unclear_answer_is_asked_again(value):
    with pytest.raises(ValueError, match="Ask the caller"):
        yes_or_no(value)
