"""Input layer: risk profile from two five-item questionnaires (Röser 2026, section 3.2.1).

Each answer s ∈ {1, 3, 5} (1 low, 3 moderate, 5 high risk). Dimension score S_d = Σ s over its five items,
d ∈ {tolerance, willingness}, so S_d ∈ {5, 7, …, 25}. Classification with τ1 = 12 and τ2 = 18:

    averse   if 5  ≤ S_d ≤ 12
    neutral  if 12 < S_d ≤ 18
    seeking  if 18 < S_d ≤ 25

Overall profile P = min(C(S_tolerance), C(S_willingness)) with averse ≺ neutral ≺ seeking (conservative).
The question wording is written for Open Company Facts (not taken from the dissertation). The web app computes the
profile in the browser; this module is the reference implementation used by tests, the API and MCP.
"""
from __future__ import annotations

from app.i18n import pick, tl

PROFILES = ("averse", "neutral", "seeking")
TAU1, TAU2 = 12, 18
ANSWER_VALUES = (1, 3, 5)

# (id, question, [(value, answer text)]) — tolerance = capacity to bear losses, willingness = attitude.
# Texts are (English, German) pairs, resolved per request in questionnaire().
TOLERANCE = [
    ("horizon", ("How long could the money stay invested without you needing it?",
                 "Wie lange könnte das Geld angelegt bleiben, ohne dass Sie es brauchen?"),
     [(1, ("Less than 3 years", "Weniger als 3 Jahre")), (3, ("3 to 7 years", "3 bis 7 Jahre")),
      (5, ("More than 7 years", "Mehr als 7 Jahre"))]),
    ("debt", ("How large are your debts (loans, credit) compared with your yearly income?",
              "Wie hoch sind Ihre Schulden (Darlehen, Kredite) im Vergleich zu Ihrem Jahreseinkommen?"),
     [(1, ("More than one year's income", "Mehr als ein Jahreseinkommen")), (3, ("Up to one year's income", "Bis zu einem Jahreseinkommen")),
      (5, ("No meaningful debt", "Keine nennenswerten Schulden"))]),
    ("assets", ("What share of your total savings would this investment be?",
                "Welchen Anteil an Ihren gesamten Ersparnissen hätte diese Anlage?"),
     [(1, ("More than half", "Mehr als die Hälfte")), (3, ("Between a fifth and a half", "Zwischen einem Fünftel und der Hälfte")),
      (5, ("Less than a fifth", "Weniger als ein Fünftel"))]),
    ("income", ("How secure is your regular income over the next years?",
                "Wie sicher ist Ihr regelmäßiges Einkommen in den nächsten Jahren?"),
     [(1, ("Uncertain or irregular", "Unsicher oder unregelmäßig")), (3, ("Fairly secure", "Recht sicher")),
      (5, ("Very secure, with reserves for emergencies", "Sehr sicher, mit Rücklagen für Notfälle"))]),
    ("objective", ("What is the main goal of this money?", "Was ist das Hauptziel dieses Geldes?"),
     [(1, ("Keep its value", "Werterhalt")), (3, ("Steady growth with some income", "Stetiges Wachstum mit etwas laufendem Ertrag")),
      (5, ("Maximum long-term growth", "Größtmögliches langfristiges Wachstum"))]),
]
WILLINGNESS = [
    ("drop", ("The investment falls 20% in a few weeks. What would you most likely do?",
              "Die Anlage fällt in wenigen Wochen um 20 %. Was würden Sie am ehesten tun?"),
     [(1, ("Sell to stop further losses", "Verkaufen, um weitere Verluste zu vermeiden")), (3, ("Wait and keep it", "Abwarten und halten")),
      (5, ("Buy more at the lower price", "Zum niedrigeren Kurs nachkaufen"))]),
    ("tradeoff", ("Which matters more to you?", "Was ist Ihnen wichtiger?"),
     [(1, ("Security, even with low returns", "Sicherheit, auch bei niedriger Rendite")), (3, ("A balance of both", "Ein Ausgleich aus beidem")),
      (5, ("High returns, accepting large swings", "Hohe Rendite, mit großen Schwankungen"))]),
    ("swings", ("How do yearly ups and downs of your savings feel to you?",
                "Wie empfinden Sie jährliche Schwankungen Ihrer Ersparnisse?"),
     [(1, ("Stressful, I check often", "Belastend, ich sehe oft nach")), (3, ("Acceptable within limits", "In Grenzen akzeptabel")),
      (5, ("Normal, I rarely look", "Normal, ich sehe selten nach"))]),
    ("experience", ("How have you dealt with losses on investments before?",
                    "Wie sind Sie bisher mit Verlusten bei Geldanlagen umgegangen?"),
     [(1, ("I have none, or they upset me a lot", "Ich habe keine Erfahrung damit, oder sie haben mich sehr beunruhigt")),
      (3, ("Uncomfortable but I stayed calm", "Unangenehm, aber ich blieb ruhig")),
      (5, ("I see them as part of investing", "Ich sehe sie als Teil der Geldanlage"))]),
    ("choice", ("Which yearly outcome range would you choose?", "Welche jährliche Ergebnisspanne würden Sie wählen?"),
     [(1, ("-2% to +4%", "-2 % bis +4 %")), (3, ("-10% to +15%", "-10 % bis +15 %")), (5, ("-25% to +35%", "-25 % bis +35 %"))]),
]


def classify(score: int) -> str:
    if not 5 <= score <= 25:
        raise ValueError(tl("dimension score must be between 5 and 25", "der Wert einer Dimension muss zwischen 5 und 25 liegen"))
    return "averse" if score <= TAU1 else "neutral" if score <= TAU2 else "seeking"


def lower(a: str, b: str) -> str:
    return PROFILES[min(PROFILES.index(a), PROFILES.index(b))]


def compute(tolerance: list[int], willingness: list[int]) -> dict:
    """Score both dimensions (five answers each, values 1/3/5) and derive the conservative profile P."""
    for name, ans in (("tolerance", tolerance), ("willingness", willingness)):
        if len(ans) != 5 or any(a not in ANSWER_VALUES for a in ans):
            raise ValueError(tl(f"{name}: five answers with values 1, 3 or 5 are required",
                                f"{name}: fünf Antworten mit den Werten 1, 3 oder 5 sind erforderlich"))
    st, sw = sum(tolerance), sum(willingness)
    ct, cw = classify(st), classify(sw)
    return {"tolerance": {"score": st, "category": ct}, "willingness": {"score": sw, "category": cw},
            "profile": lower(ct, cw), "thresholds": {"tau1": TAU1, "tau2": TAU2}}


def questionnaire() -> dict:
    def block(items):
        return [{"id": i, "question": pick(q), "answers": [{"value": v, "label": pick(t)} for v, t in a]} for i, q, a in items]
    return {"tolerance": block(TOLERANCE), "willingness": block(WILLINGNESS),
            "thresholds": {"tau1": TAU1, "tau2": TAU2}, "profiles": list(PROFILES),
            "note": tl("Teaching tool after Röser (2026). Not investment advice and not a MiFID II suitability "
                       "assessment. Answers stay in your browser.",
                       "Lehrwerkzeug nach Röser (2026). Keine Anlageberatung und keine Geeignetheitsprüfung nach "
                       "MiFID II. Die Antworten bleiben in Ihrem Browser.")}
