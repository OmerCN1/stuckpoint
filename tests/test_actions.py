import pytest

from stuckpoint.actions import Action, InvalidReply, parse_reply


def test_parses_a_click():
    a = parse_reply('{"thought":"Butona basıyorum","action":"click","x":150,"y":475,"text":""}')
    assert a == Action("click", "Butona basıyorum", 150, 475, "")


def test_parses_a_choice_from_a_list():
    a = parse_reply('{"thought":"x","action":"choose","x":0,"y":0,"text":"Ankara"}')
    assert (a.kind, a.text) == ("choose", "Ankara")


def test_unused_fields_may_be_missing():
    assert parse_reply('{"thought":"Bitti","action":"done"}').kind == "done"


@pytest.mark.parametrize(
    "reply",
    [
        "",
        "not json",
        "[]",
        '{"thought":"x","action":"fly"}',
        '{"thought":"x","action":"click"}',
        '{"thought":"x","action":"click","x":1200,"y":10}',
        '{"thought":"x","action":"click","x":-1,"y":10}',
        '{"thought":"x","action":"click","x":true,"y":10}',
        '{"thought":"x","action":"type","x":10,"y":10,"text":""}',
        '{"thought":"x","action":"choose","text":""}',
        '{"thought":5,"action":"done"}',
    ],
)
def test_rejects_unusable_replies(reply):
    with pytest.raises(InvalidReply):
        parse_reply(reply)
