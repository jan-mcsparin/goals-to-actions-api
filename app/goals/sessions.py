"""What a goal's sessions are called (spec `session-names`). Pure code."""

# Plural endings that drop "es"; any other "s" but "ss" drops just the "s".
ES_ENDINGS = ("sses", "ches", "shes", "xes")


def session_title(kind: str, unit: str, label: str) -> str:
    """A count target's sessions are its unit in the singular ("lifting sessions" →
    "Lifting session"); an amount target's unit isn't a session ("miles"), so they keep the
    goal's label."""
    if kind != "count":
        return label
    single = singular(unit) or unit  # "s" alone has no singular, and a title can't be blank
    return single[:1].upper() + single[1:]


def singular(plural: str) -> str:
    """By ending, with no dictionary: a unit it gets wrong can be typed in the singular."""
    if plural.endswith("ies"):
        return plural[:-3] + "y"
    if plural.endswith(ES_ENDINGS):
        return plural[:-2]
    if plural.endswith("s") and not plural.endswith("ss"):
        return plural[:-1]
    return plural
