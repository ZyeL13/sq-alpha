"""Chronicles v2 identity — the publication name, subtitle, tagline,
and philosophy for the long-form articles ("Records of an
Unwritten Era").

Constants only: no imports, so any module (generators, schedulers)
can use them without import cycles. The article byline/footer is
wired by the coordinator at integration — this module provides the
constants, it does not assemble a footer.
"""

NAME = "Records of an Unwritten Era"
SUBTITLE = "ZYEL · DATA-DRIVEN LITERARY INTELLIGENCE"
TAGLINE = ("Every movement leaves a record. "
           "Not every record reveals its meaning.")
PHILOSOPHY = [
    "Data determines what happened.",
    "Context determines what matters.",
    "Narrative determines how it is understood.",
    "Uncertainty determines where the story must stop.",
]
