"""Answers worded by Gemini from computed facts (app/ai/wording.py): the guard rails,
the facts the router builds, and the fallback to the template. Gemini itself is faked."""

from datetime import date, timedelta
from types import SimpleNamespace

from app.ai import wording
from app.routers import ai as ai_router

TODAY = date.today()


def _ai(client, text, lang="en"):
    res = client.post("/api/ai", json={"text": text, "mode": "speech", "lang": lang})
    assert res.status_code == 200, res.text
    return res.json()


class FakeWriter:
    """Stands in for AnswerWriter: returns `sentence` (or None), remembering the facts it got."""

    def __init__(self, sentence):
        self.sentence = sentence
        self.facts = None
        self.lang = None

    def write(self, facts, lang):
        self.facts, self.lang = facts, lang
        return self.sentence


def use(monkeypatch, writer):
    monkeypatch.setattr(ai_router, "get_answer_writer", lambda: writer)
    return writer


# --- the guard rails --------------------------------------------------------------------


def test_numbers_are_read_with_indian_commas_and_decimals():
    assert wording.numbers_in("4,610 rupees, 1,50,000 and 12.5% on 5 December") == {4610, 150000, 12.5, 5}


def test_check_rejects_a_number_that_is_not_in_the_facts():
    facts = {"amount_rupees": 4610, "period": "this month"}
    assert wording.check("You spent 4610 rupees this month.", facts, "en") == "You spent 4610 rupees this month."
    assert wording.check("You spent about 4600 rupees this month.", facts, "en") is None  # rounded
    assert wording.check("You spent 4,610 rupees, 150 a day.", facts, "en") is None  # worked out


def test_check_rejects_the_wrong_language_markdown_and_rubbish():
    facts = {"amount_rupees": 250}
    assert wording.check("You spent 250 rupees.", facts, "ta") is None  # Tamil asked, English written
    assert wording.check("250 ரூபாய் செலவு.", facts, "en") is None
    assert wording.check("250 ரூபாய் செலவு.", facts, "ta") == "250 ரூபாய் செலவு."
    assert wording.check("**250** rupees", facts, "en") is None
    assert wording.check("", facts, "en") is None and wording.check(None, facts, "en") is None
    assert wording.check("x" * 400, facts, "en") is None
    assert wording.check('  "250 rupees spent."  ', facts, "en") == "250 rupees spent."


def test_spoken_turns_digits_into_words_for_the_voice():
    assert wording.spoken("You spent 4610 rupees, 1310 more than last month.", "en") == \
        "You spent four thousand six hundred ten rupees, one thousand three hundred ten more than last month."
    assert wording.spoken("Food took 43% of it.", "en") == "Food took forty three percent of it."
    assert wording.spoken("1500 rupees for Fuel, on 3 December.", "en") == \
        "one thousand five hundred rupees for Fuel, on 3 December."  # a date stays readable
    assert wording.spoken("இந்த மாசம் 250 ரூபாய் செலவு.", "ta") == "இந்த மாசம் இருநூற்று ஐம்பது ரூபாய் செலவு."
    assert wording.spoken("1,50,000 ரூபாய்", "ta") == "ஒரு லட்சத்து ஐம்பது ஆயிரம் ரூபாய்"


# --- the writer, with the API call faked ---------------------------------------------------


class FakeModels:
    def __init__(self, text):
        self.text = text
        self.calls = []

    def generate_content(self, **kwargs):
        self.calls.append(kwargs)
        if isinstance(self.text, Exception):
            raise self.text
        return SimpleNamespace(text=self.text)


def fake_client(monkeypatch, text):
    models = FakeModels(text)
    monkeypatch.setattr(wording, "_client", lambda key, timeout: SimpleNamespace(models=models))
    return models


def test_writer_sends_the_facts_and_checks_the_reply(monkeypatch):
    models = fake_client(monkeypatch, "இந்த மாசம் சாப்பாட்டுக்கு 4610 ரூபாய் செலவு, போன மாசத்தை விட 1310 அதிகம்.")
    facts = {"amount_rupees": 4610, "previous_amount_rupees": 3300, "difference_rupees": 1310}
    out = wording.AnswerWriter("key", "gemini-test").write(facts, "ta")
    assert out.startswith("இந்த மாசம்") and "1310" in out
    sent = models.calls[0]
    assert sent["model"] == "gemini-test"
    assert '"amount_rupees": 4610' in sent["contents"]
    assert "Tamil" in sent["config"].system_instruction


def test_writer_gives_up_when_the_model_is_slow(monkeypatch):
    import time

    class Slow:
        def generate_content(self, **kwargs):
            time.sleep(0.5)
            return SimpleNamespace(text="You spent 1 rupee.")

    monkeypatch.setattr(wording, "_client", lambda key, timeout: SimpleNamespace(models=Slow()))
    assert wording.AnswerWriter("key", "m", wait_ms=100).write({"amount_rupees": 1}, "en") is None
    assert wording.AnswerWriter("key", "m", wait_ms=2000).write({"amount_rupees": 1}, "en") == "You spent 1 rupee."


def test_writer_returns_none_on_failure_or_a_bad_sentence(monkeypatch):
    fake_client(monkeypatch, RuntimeError("504 DEADLINE_EXCEEDED"))
    assert wording.AnswerWriter("key", "m").write({"amount_rupees": 1}, "en") is None
    fake_client(monkeypatch, "You spent 999 rupees.")  # not in the facts
    assert wording.AnswerWriter("key", "m").write({"amount_rupees": 1}, "en") is None


def test_writer_is_off_without_a_key_or_when_switched_off(monkeypatch):
    from app.config import settings

    assert wording.get_answer_writer() is None  # tests run without a key
    monkeypatch.setattr(settings, "gemini_api_key", "test-key")
    writer = wording.get_answer_writer()
    assert writer is not None and writer.model == settings.gemini_model and writer.wait_ms == 4000
    monkeypatch.setattr(settings, "ai_wording_wait_ms", 6000)
    assert wording.get_answer_writer().wait_ms == 6000
    monkeypatch.setattr(settings, "ai_wording", False)
    assert wording.get_answer_writer() is None


# --- through the route ----------------------------------------------------------------------


def test_an_answer_is_worded_by_the_ai_and_spoken_in_words(client, monkeypatch):
    summary = client.get("/api/summary", params={"period": "month"}).json()
    spent = summary["expense"]
    writer = use(monkeypatch, FakeWriter(f"This month you spent {spent:g} rupees, mostly on food."))
    out = _ai(client, "How much did we spend this month?")
    assert out["action"] == "answer" and out["wording"] == "ai"
    assert out["answer"]["amount"] == spent  # the number still comes from the ledger
    assert out["speak_text"].startswith("This month you spent") and "rupees" in out["speak_text"]
    assert not any(ch.isdigit() for ch in out["speak_text"])  # digits became words for the voice
    assert writer.lang == "en"
    assert writer.facts["question"] == "total_expense" and writer.facts["amount_rupees"] == spent
    assert writer.facts["period"] == "this month" and writer.facts["plain_answer"].startswith("You spent")
    assert writer.facts["top_categories"][0]["category"]  # the biggest category is there to mention


def test_the_facts_compare_with_the_previous_period(client, monkeypatch):
    meta = client.get("/api/meta").json()
    cash = next(a["id"] for a in meta["accounts"] if a["type"] == "CASH")
    food = next(c["id"] for c in meta["categories"] if c["key"] == "food_dining")
    # a known entry today and one yesterday, then ask about today
    for d, amount in ((TODAY, 300), (TODAY - timedelta(days=1), 100)):
        res = client.post("/api/transactions", json={"type": "EXPENSE", "amount": amount, "account_id": cash,
                                                     "category_id": food, "date": d.isoformat(), "source": "FORM"})
        assert res.status_code == 201, res.text
    today_total = client.get("/api/summary", params={"period": "today"}).json()["expense"]
    yday_total = client.get("/api/summary", params={"period": "yesterday"}).json()["expense"]
    writer = use(monkeypatch, FakeWriter(None))
    _ai(client, "how much did I spend today")
    f = writer.facts
    assert f["amount_rupees"] == today_total and f["previous_period"] == "yesterday"
    assert f["previous_amount_rupees"] == yday_total
    assert f["difference_rupees"] == round(abs(today_total - yday_total), 2)
    assert f["change"] == ("more" if today_total > yday_total else "less" if today_total < yday_total else "same")


def test_when_the_ai_has_nothing_good_the_template_speaks(client, monkeypatch):
    use(monkeypatch, FakeWriter(None))
    out = _ai(client, "How much did we spend this month?")
    assert out["wording"] == "template" and out["speak_text"].startswith("You spent")

    class Boom:
        def write(self, facts, lang):
            raise RuntimeError("unexpected")

    use(monkeypatch, Boom())
    out = _ai(client, "what is my cash balance")
    assert out["action"] == "answer" and out["wording"] == "template"


def test_without_a_key_answers_use_the_template_and_say_so(client):
    out = _ai(client, "How much did we spend this month?")
    assert out["wording"] == "template"
    out = _ai(client, "lunch 250 cash")
    assert out["action"] == "confirm" and out["wording"] is None  # only answers carry it


def test_tamil_answer_facts_use_tamil_names(client, monkeypatch):
    writer = use(monkeypatch, FakeWriter(None))
    out = _ai(client, "என் பணம் இருப்பு எவ்வளவு", lang="ta")
    assert out["action"] == "answer"
    assert writer.lang == "ta" and writer.facts["language"] == "Tamil"
    assert writer.facts["question"] in ("balance", "total_balance")


def test_balance_and_entries_facts(client, monkeypatch):
    writer = use(monkeypatch, FakeWriter(None))
    out = _ai(client, "what is my cash balance")
    assert out["answer"]["metric"] == "balance"
    assert writer.facts["account"] == "Cash" and "balance_rupees" in writer.facts or "owed_rupees" in writer.facts
    writer = use(monkeypatch, FakeWriter(None))
    out = _ai(client, "what was my biggest expense this month")
    assert out["answer"]["metric"] == "largest_expense"
    assert writer.facts["amount_rupees"] == out["answer"]["amount"] and writer.facts["date"]
