"""Classify consent-banner button labels, in English and French.

Order matters: "Accepter uniquement les nécessaires" must count as a reject, and
"Accepter la sélection" as saving custom choices, so those are checked before plain accept.
"""

import re
import unicodedata

MAX_LABEL_LEN = 70


def normalise(text: str) -> str:
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = text.replace("’", "'").replace(" ", " ")
    return re.sub(r"\s+", " ", text).strip().lower()


def _words(*phrases: str) -> re.Pattern:
    return re.compile(r"(?<![a-z])(?:" + "|".join(phrases) + r")(?![a-z])")


REJECT = _words(
    r"tout refuser", r"refuser", r"refuse", r"je refuse", r"reject", r"reject all", r"rejeter",
    r"decline", r"deny", r"disagree", r"non merci", r"no thanks", r"do not accept", r"ne pas accepter",
    r"continuer sans accepter", r"continue without accepting",
    r"(?:only|strictly) (?:the )?(?:necessary|essential)", r"(?:necessary|essential)(?: cookies)? only",
    r"use (?:only )?necessary cookies(?: only)?", r"accept (?:only )?(?:necessary|essential|required)",
    r"(?:temoins|cookies) (?:necessaires|essentiels) seulement",
    r"(?:necessaires|essentiels|requis) (?:seulement|uniquement)",
    r"uniquement (?:les )?(?:temoins |cookies )?(?:necessaires|essentiels|requis)",
    r"accepter (?:seulement|uniquement) (?:les )?(?:temoins |cookies )?(?:necessaires|essentiels|requis)",
)

SAVE = _words(
    r"enregistrer", r"sauvegarder", r"confirmer", r"valider", r"appliquer", r"save", r"confirm",
    r"apply", r"submit", r"accepter (?:la|ma|mes) (?:selection|choix)", r"accept (?:the |my )?(?:selection|choices)",
    r"allow selection", r"autoriser la selection",
)

ACCEPT = _words(
    r"tout accepter", r"accepter", r"j'accepte", r"accept", r"accept all", r"i accept", r"agree", r"i agree",
    r"allow all", r"allow cookies", r"tout autoriser", r"autoriser", r"consentir", r"j'y consens",
    r"got it", r"d'accord", r"compris", r"j'ai compris", r"ok",
)

SETTINGS = _words(
    r"parametres", r"parametrer", r"personnaliser", r"gerer", r"preferences", r"options", r"reglages",
    r"settings", r"customi[sz]e", r"manage", r"more choices", r"plus de choix", r"choisir",
    r"configurer", r"configure",
)

KINDS = (("reject", REJECT), ("save", SAVE), ("accept", ACCEPT), ("settings", SETTINGS))


def classify(label: str) -> str | None:
    text = normalise(label)
    if not text or len(text) > MAX_LABEL_LEN:
        return None
    for kind, pattern in KINDS:
        if pattern.search(text):
            return kind
    return None
