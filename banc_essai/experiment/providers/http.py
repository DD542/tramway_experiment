"""Envoi HTTPS commun aux adaptateurs réels, avec la bibliothèque standard seulement.

La clé vient d'une variable d'environnement. Elle ne va que dans l'en-tête de la requête : ni dans les données
enregistrées, ni dans les messages d'erreur.
"""
import json
import os
import re
import socket
import urllib.error
import urllib.request
from http.client import HTTPException

from .base import ErreurConfiguration, ErreurTechnique, Fournisseur

DELAI = 120
PASSAGERES = {408, 409, 425, 429, 500, 502, 503, 504, 520, 522, 524, 529}
SANS_CREDIT = ("insufficient_quota", "insufficient balance", "credit balance", "billing_hard_limit")


class _SansRedirection(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None         # une redirection emporterait la clé vers une autre adresse


_ouvrir = urllib.request.build_opener(_SansRedirection).open


class FournisseurHTTP(Fournisseur):
    url = ""
    variable = ""           # nom de la variable d'environnement qui contient la clé

    def __init__(self, modele, max_jetons):
        super().__init__(modele, max_jetons)
        self._cle = os.environ.get(self.variable, "").strip()
        if not self._cle:
            raise ErreurConfiguration(f"variable d'environnement {self.variable} absente")

    def entetes(self):
        return {"Authorization": f"Bearer {self._cle}"}

    def _propre(self, texte):
        texte = str(texte).replace(self._cle, "[clé]")
        return re.sub(r"\S*(?:sk-|\*{3,})\S*", "[clé]", texte)[:300]

    def poster(self, corps):
        requete = urllib.request.Request(self.url, json.dumps(corps).encode("utf-8"), method="POST",
                                         headers={"Content-Type": "application/json", **self.entetes()})
        try:
            with _ouvrir(requete, timeout=DELAI) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            try:
                detail = e.read(20000).decode("utf-8", "replace")
            except (OSError, HTTPException):
                detail = ""
            message = self._propre(f"HTTP {e.code} {detail}")
            if e.code in PASSAGERES and not any(x in detail.lower() for x in SANS_CREDIT):
                raise ErreurTechnique(message) from None
            raise ErreurConfiguration(message) from None
        except urllib.error.URLError as e:      # connexion jamais établie, sauf délai dépassé pendant l'envoi
            raise ErreurTechnique(self._propre(e.reason), isinstance(e.reason, TimeoutError)
                                  and not isinstance(e.reason, socket.gaierror)) from None
        except (OSError, HTTPException, ValueError) as e:       # coupure ou réponse illisible après l'envoi
            raise ErreurTechnique(self._propre(e), facturable=True) from None
