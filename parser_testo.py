"""Parser dei copioni.

Formato:
  [NOME]            -> inizia la battuta di un personaggio
  riga vuota        -> spazio normale tra battute
  due righe vuote   -> pausa lunga dopo la battuta
  /+ testo +\\      -> grassetto
  /* testo *\\      -> sfondo giallo
I codici possono estendersi su piu' righe e non compaiono a schermo.
"""
import re
from dataclasses import dataclass, field

TOKEN = re.compile(r"(/\+|\+\\|/\*|\*\\)")
NOME = re.compile(r"^\s*\[([^\]]+)\]\s*$")


@dataclass
class Run:
    text: str
    bold: bool = False
    mark: bool = False


@dataclass
class Speech:
    character: str
    lines: list = field(default_factory=list)  # list[list[Run]]; lista vuota = riga vuota
    long_pause: bool = False


def _parse_line(raw, state):
    runs = []
    for part in TOKEN.split(raw):
        if part == "/+":
            state["bold"] = True
        elif part == "+\\":
            state["bold"] = False
        elif part == "/*":
            state["mark"] = True
        elif part == "*\\":
            state["mark"] = False
        elif part:
            runs.append(Run(part, state["bold"], state["mark"]))
    return runs


def parse_text(text):
    speeches = []
    cur = None
    blanks = 0
    state = {"bold": False, "mark": False}
    for raw in text.splitlines():
        m = NOME.match(raw)
        if m:
            if cur is not None and blanks >= 2:
                cur.long_pause = True
            cur = Speech(m.group(1).strip().upper())
            speeches.append(cur)
            blanks = 0
            state = {"bold": False, "mark": False}
            continue
        if not raw.strip():
            blanks += 1
            continue
        if cur is None:
            cur = Speech("")
            speeches.append(cur)
        if blanks and cur.lines:
            cur.lines.append([])
        blanks = 0
        cur.lines.append(_parse_line(raw, state))
    return speeches
