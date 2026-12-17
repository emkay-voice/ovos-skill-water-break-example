# Water break – made with Emkay Blocks (https://blocks.emkay.ai).
# The blocks are in blocks.json in the repository; open it in Emkay Blocks to change them.
from datetime import timedelta
from ovos_utils.time import now_local
from ovos_workshop.decorators import intent_handler
from ovos_workshop.skills import OVOSSkill


def _is_weekend(skill):
    """True on Saturday and Sunday, where the device is."""
    from ovos_utils.time import now_local
    return now_local().isoweekday() >= 6


def _sensor(skill, sensor):
    """A reading of the device's own sensors (ovos.phal.sensor.get) – "" when there is none."""
    from ovos_bus_client.message import Message
    answer = skill.bus.wait_for_response(Message("ovos.phal.sensor.get", {"sensor_ids": [sensor]}),
                                         "ovos.phal.sensor.get.response", timeout=2)
    reading = (answer.data.get("sensors") or {}).get(sensor) if answer else None
    return reading["state"] if reading else ""


ATTENTION_BUTTONS = {
    "done": {"en": "Done", "da": "Færdig", "de": "Erledigt", "nl": "Klaar", "fr": "Fait", "es": "Hecho",
             "it": "Fatto", "pt": "Feito", "ca": "Fet", "gl": "Feito", "eu": "Eginda"},
    "start": {"en": "Start", "da": "Start", "de": "Start", "nl": "Start", "fr": "Commencer", "es": "Empezar",
              "it": "Inizia", "pt": "Começar", "ca": "Comença", "gl": "Comezar", "eu": "Hasi"},
    "later": {"en": "Later", "da": "Senere", "de": "Später", "nl": "Later", "fr": "Plus tard", "es": "Luego",
              "it": "Più tardi", "pt": "Mais tarde", "ca": "Més tard", "gl": "Despois", "eu": "Geroago"},
    "yes": {"en": "Yes", "da": "Ja", "de": "Ja", "nl": "Ja", "fr": "Oui", "es": "Sí",
            "it": "Sì", "pt": "Sim", "ca": "Sí", "gl": "Si", "eu": "Bai"},
    "no": {"en": "No", "da": "Nej", "de": "Nein", "nl": "Nee", "fr": "Non", "es": "No",
           "it": "No", "pt": "Não", "ca": "No", "gl": "Non", "eu": "Ez"},
    "ok": {"en": "OK", "da": "OK", "de": "OK", "nl": "OK", "fr": "OK", "es": "Vale",
           "it": "OK", "pt": "OK", "ca": "D'acord", "gl": "Vale", "eu": "Ados"},
}


def _attention(skill, text, buttons):
    """Ask the device to get the user's attention (ovos.attention), with buttons like "done/later"."""
    from ovos_bus_client.message import Message
    lang = (skill.lang or "en").split("-")[0].lower()
    actions = []
    for n, word in enumerate([w for w in buttons.split("/") if w and w != "none"]):
        words = ATTENTION_BUTTONS.get(word, {})
        action = {"id": "first" if n == 0 else "second", "label": words.get(lang) or words.get("en") or word}
        if n:
            action["focus"] = False                  # the second ("Later") leaves you where you are
        actions.append(action)
    skill.bus.emit(Message("ovos.attention", {"id": f"{skill.skill_id}.attention",
                                              "text": text, "actions": actions}))


def _logbook_local(skill):
    """The skill's own logbook on this device: [[time, kind]], the last 1000."""
    book = skill.settings.get("__logbook")
    return book if isinstance(book, list) else []


def _happened(skill, kind):
    """Write in the logbook that something happened – on all my Emkays with My Emkay, else here."""
    import time
    from ovos_bus_client.message import Message
    kind = str(kind or "").strip().lower()
    written = skill.bus.wait_for_response(Message("ovos.sync.event", {"ns": skill.skill_id, "kind": kind, "data": {}}),
                                          "ovos.sync.event.response", timeout=2)
    if written:
        return
    book = (_logbook_local(skill) + [[time.time(), kind]])[-1000:]
    skill.settings["__logbook"] = book
    skill.settings.store()


def _times_happened(skill, kind, when):
    """How many times something happened today, this week (since Monday) or ever."""
    from datetime import timedelta
    from ovos_bus_client.message import Message
    from ovos_utils.time import now_local
    kind = str(kind or "").strip().lower()
    midnight = now_local().replace(hour=0, minute=0, second=0, microsecond=0)
    since = {"today": midnight, "week": midnight - timedelta(days=midnight.weekday())}.get(when)
    since = since.timestamp() if since else 0
    found = skill.bus.wait_for_response(Message("ovos.sync.events", {"ns": skill.skill_id, "kind": kind, "since": since}),
                                        "ovos.sync.events.response", timeout=2)
    if found:
        return len([e for e in found.data.get("events") or [] if float(e.get("t") or 0) >= since])
    return len([1 for t, k in _logbook_local(skill) if k == kind and t >= since])


def _face_expression(skill, name, seconds):
    """An expression on Emkay's face for a moment – happy, laughing, a wink … (ovos.face.expression). Inside *Emkay does these expressions* it is one of the steps."""
    from ovos_bus_client.message import Message
    step = {"name": name, "seconds": max(0.3, min(30.0, float(seconds or 2)))}
    building = getattr(skill, "_face_steps_building", None)
    if building is not None:
        building.append(step)
    else:
        skill.bus.emit(Message("ovos.face.expression", step))


def _attention_clear(skill):
    """Take this skill's notification away again (ovos.attention.clear)."""
    from ovos_bus_client.message import Message
    skill.bus.emit(Message("ovos.attention.clear", {"id": f"{skill.skill_id}.attention"}))


class WaterBreakSkill(OVOSSkill):
    def initialize(self):
        # the skill's variables: there between sentences while the skill runs
        self.glasses = None
        self.schedule_repeating_event(self._every_minutes, now_local() + timedelta(minutes=45), 45 * 60, name="_every_minutes")
        self.add_event("ovos.attention.action", self._when_attention_tapped)   # a tap on the notification (ovos-phal-plugin-browser)
        self.add_event("ovos.attention.action", self._when_attention_tapped_2)   # a tap on the notification (ovos-phal-plugin-browser)

    @intent_handler("i_drank_my_water.intent")
    def handle_i_drank_my_water(self, message):
        _attention_clear(self)
        _happened(self, "water")
        self.glasses = _times_happened(self, "water", "today")
        self.speak_dialog("say_5", {"glasses": self.glasses})
        self.speak_dialog("say_6")
        _face_expression(self, "proud", 2)

    def _every_minutes(self, message=None):
        if not _is_weekend(self) and _sensor(self, "presence_user_active") != False:
            _attention(self, self.load_lang(lang=self.lang).render_dialog("attention_1", None), "done/later")
            self.speak_dialog("say_1")

    def _when_attention_tapped(self, message=None):
        if not message or message.data.get("id") != f"{self.skill_id}.attention" or message.data.get("action") != "first":
            return
        _happened(self, "water")
        self.glasses = _times_happened(self, "water", "today")
        self.speak_dialog("say_2", {"glasses": self.glasses})
        self.speak_dialog("say_3")
        _face_expression(self, "proud", 2)

    def _in_minutes(self, message=None):
        _attention(self, self.load_lang(lang=self.lang).render_dialog("attention_2", None), "done/later")

    def _when_attention_tapped_2(self, message=None):
        if not message or message.data.get("id") != f"{self.skill_id}.attention" or message.data.get("action") != "second":
            return
        self.speak_dialog("say_4")
        self.schedule_event(self._in_minutes, float(10) * 60, name="_in_minutes")
