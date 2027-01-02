"""The engine was written for a computer, and says so in its explanations. This puts the words of a phone in their place."""
from __future__ import annotations

import re
from dataclasses import replace

# In this order: the first ones are longer versions of the later ones
WORDS = [(re.compile(pattern), word) for pattern, word in (
    (r"your computer or phone\b", "your phone"), (r"\bcomputer or home network\b", "phone or home network"), (r"\bcomputers\b", "phones"), (r"\bComputers\b", "Phones"),
    (r"\bcomputer\b", "phone"), (r"\bComputer\b", "Phone"), (r"\bGraphics card\b", "Graphics chip"), (r"\bgraphics card\b", "graphics chip"), (r"\bWindows\b", "Android"),
    (r"\bkind of hardware\b", "kind of phone"), (r"\bon your disk\b", "on your phone"), (r"\bof your disk\b", "of your phone’s storage"), (r"\bDisk space\b", "Storage space"),
    (r"\bProgram(s?)\b", r"App\1"), (r"\bprogram(s?)\b", r"app\1"), (r"\bMouse\b", "Finger"), (r"Follows your mouse or finger\b", "Follows your finger"),
    (r"\bclick the icon\b", "tap the icon"), (r"\bClick the icon\b", "Tap the icon"), (r"\bclicked\b", "tapped"), (r"\bclick\b", "tap"), (r"\bUse a private window\b", "Use a private tab"),
    (r"\bThat shows which apps you installed\b", "That shows which brand your phone is"), (r"\bin a private window\b", "in a private tab"), (r"\bevery key you press\b", "everything you type"), (r"\bto the keyboard\b", "to what is typed"),
)]


def say(text: str) -> str:
    for pattern, word in WORDS:
        text = pattern.sub(word, text)
    return text


def use() -> None:
    from webinsights import companies, machine, risk, watch

    for name, fact in machine.FACTS.items():
        machine.FACTS[name] = replace(fact, label=say(fact.label), text=say(fact.text))
    for name, purpose in companies.PURPOSES.items():
        companies.PURPOSES[name] = replace(purpose, label=say(purpose.label), text=say(purpose.text))
    for name, (label, most) in risk.PARTS.items():
        risk.PARTS[name] = (say(label), most)
    reason, explain = risk.Reason, watch._explain
    risk.Reason = lambda part, points, title, text, advice="": reason(part, points, say(title), say(text), say(advice))
    watch._explain = lambda problem: say(explain(problem))
