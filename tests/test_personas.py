import io

import pytest
from PIL import Image, ImageDraw

from stuckpoint.fields import KINDS
from stuckpoint.measure import StepRecord
from stuckpoint.browser import Result, Target
from stuckpoint.personas import MERT, NERMIN, PERSONAS, build_prompt


def png(size=(1000, 700)):
    image = Image.new("RGB", size, "white")
    ImageDraw.Draw(image).line((500, 0, 500, 700), fill="black", width=1)
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


def darkest(data):
    return Image.open(io.BytesIO(data)).convert("L").getextrema()[0]


def test_limits():
    assert (NERMIN.step_limit, MERT.step_limit) == (20, 10)


def test_nermin_sees_a_blurred_picture_of_the_same_size():
    seen = NERMIN.view(png())
    assert Image.open(io.BytesIO(seen)).size == (1000, 700)
    assert darkest(png()) == 0 and darkest(seen) > 100


def test_mert_sees_the_picture_unchanged():
    assert MERT.view(png()) == png()


@pytest.mark.parametrize("persona", PERSONAS)
def test_identity_is_complete_and_clearly_fake(persona):
    assert set(persona.identity) == set(KINDS)
    assert persona.identity["email"].endswith("@example.com")
    assert set(persona.identity["card"]) <= {"0", " "}


@pytest.mark.parametrize("persona", PERSONAS)
def test_persona_is_told_exactly_what_the_tool_will_type(persona):
    system, _ = build_prompt(persona, "görev", [])
    told = system.split("use: ")[1].rstrip(".")
    typed = "; ".join(f"{k}: {persona.identity[k]}" for k in ("name", "email", "phone", "address"))
    assert told == typed and persona.identity["city"] in persona.identity["address"]


def step(n, kind="click", **kw):
    return StepRecord(n, kind, f"düşünce {n} " + "x" * 500, "/", kw.pop("result", Result(True)), "s.png", **kw)


def test_prompt_carries_persona_task_and_identity():
    system, user = build_prompt(NERMIN, "1 mavi kupa al", [])
    assert "68" in system and NERMIN.identity["email"] in system
    assert "1 mavi kupa al" in user


def test_prompt_stays_short_in_a_long_session():
    system, user = build_prompt(NERMIN, "görev", [step(i) for i in range(1, 20)])
    assert "düşünce 19" in user and "düşünce 2 " not in user
    assert len(system) + len(user) < 5000


def test_prompt_tells_what_the_picture_cannot_show():
    select = Target("s", "Şehir", True, False, options=("Ankara", "İzmir"))
    _, user = build_prompt(MERT, "görev", [step(1, result=Result(False, select))])
    assert "Ankara" in user and "İzmir" in user
    _, user = build_prompt(MERT, "görev", [step(1, result=Result(True, dialogs=["Ad gerekli"]))])
    assert "Ad gerekli" in user


def test_an_old_list_is_not_offered_again():
    select = Target("s", "Şehir", True, False, options=("Ankara",))
    _, user = build_prompt(MERT, "görev", [step(1, result=Result(False, select)), step(2)])
    assert "Ankara" not in user


def test_prompt_says_neutrally_that_a_repeat_brought_nothing_new():
    _, user = build_prompt(MERT, "görev", [step(1), step(2, result=Result(True, repeat=True))])
    assert user.count("brought nothing new") == 1


def test_prompt_says_neutrally_what_a_click_landed_on():
    picture = Target("p", "", False, False)
    _, user = build_prompt(MERT, "görev", [step(1, result=Result(False, picture, intent="miss", wanted="Contact"))])
    assert "landed on a spot that is not a button or link" in user and "Contact" not in user
    play = Target("b", "Play", True, False)
    _, user = build_prompt(MERT, "görev", [step(1, result=Result(True, play, intent="miss", wanted="Contact"))])
    assert "landed on “Play”" in user and "Contact" not in user
