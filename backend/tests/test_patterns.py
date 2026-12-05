import pytest

from rcm.crawler.patterns import classify


@pytest.mark.parametrize(
    "label, kind",
    [
        ("Tout refuser", "reject"),
        ("Refuser les témoins non essentiels", "reject"),
        ("Reject All", "reject"),
        ("Continuer sans accepter", "reject"),
        ("Accepter uniquement les témoins nécessaires", "reject"),
        ("Use necessary cookies only", "reject"),
        ("Accept only essential", "reject"),
        ("No thanks", "reject"),
        ("Tout accepter", "accept"),
        ("J’accepte", "accept"),
        ("Accept all cookies", "accept"),
        ("OK, got it", "accept"),
        ("Autoriser tous les témoins", "accept"),
        ("Paramètres des témoins", "settings"),
        ("Personnaliser", "settings"),
        ("Manage preferences", "settings"),
        ("Gérer mes choix", "settings"),
        ("Enregistrer mes choix", "save"),
        ("Confirm my choices", "save"),
        ("Accepter la sélection", "save"),
        ("Lire la politique de confidentialité", None),
        ("Bookmark", None),
        ("Okra recipes", None),
        ("", None),
    ],
)
def test_classify(label, kind):
    assert classify(label) == kind
