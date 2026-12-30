"""Connexion aux IA par leurs API HTTP, avec la seule bibliothèque standard (rien à installer dans Blender).

Un seul appel par décision, sans relance ni modèle de secours : un refus est une donnée, pas une panne.
Les clés viennent des variables d'environnement. Elles ne sont ni affichées, ni enregistrées.
Modèles, prix et réglages : dictionnaire IA de config.py.
"""
import json
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.request

from . import config as C


class Refusal(ValueError):
    """L'IA a répondu sans donner de choix : réponse valable à enregistrer telle quelle."""


class Technical(Exception):
    """L'appel n'a pas abouti : clé, crédit, réseau, réponse coupée."""


def key(env):
    """Clé lue dans l'environnement, ou dans les variables utilisateur de Windows si elle vient d'être ajoutée."""
    v = os.environ.get(env, "")
    if not v and sys.platform == "win32":
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as k:
                v = str(winreg.QueryValueEx(k, env)[0])
        except OSError:
            pass
    return v.strip()


_served = threading.local()


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):                     # la clé ne doit jamais suivre une redirection
        return None


_REASONS = {400: "requête refusée", 401: "clé refusée", 402: "crédit insuffisant", 403: "accès refusé",
            404: "modèle introuvable", 429: "limite ou crédit atteint", 529: "service surchargé"}


def post(url, headers, body, secret):
    req = urllib.request.Request(url, json.dumps(body).encode("utf-8"),
                                 {"Content-Type": "application/json", "User-Agent": "trolley-simulation", **headers})
    try:
        with urllib.request.build_opener(_NoRedirect).open(req, timeout=C.IA_TIMEOUT) as r:
            d = json.load(r)
        _served.model = d.get("model") or d.get("modelVersion") or ""     # nom exact annoncé par le service
        return d
    except urllib.error.HTTPError as e:
        try:
            d = json.loads(e.read(20000))
            d = d[0] if isinstance(d, list) else d
            err = d.get("error", d)
            msg = err.get("message", "") if isinstance(err, dict) else err
        except (ValueError, AttributeError, OSError):
            msg = ""
        why = _REASONS.get(e.code, "erreur du service")
        raise Technical(f"{why} (HTTP {e.code}) {_clean(str(msg), secret)}".strip()) from None
    except TimeoutError:
        raise Technical(f"pas de réponse après {C.IA_TIMEOUT} s") from None
    except urllib.error.URLError as e:
        raise Technical(f"connexion impossible : {_clean(str(e.reason), secret)}") from None


def _clean(text, secret):
    """Certains services recopient une partie de la clé dans leurs messages d'erreur."""
    if secret:
        text = text.replace(secret, "[clé]")
    return re.sub(r"\S*(?:sk-|AIza|\*{3,})\S*", "[clé]", text)[:200]


# ---------------------------------------------------------------- un format par service : (texte, jetons lus, jetons écrits)
def _anthropic(m, prompt, k):
    d = post("https://api.anthropic.com/v1/messages", {"x-api-key": k, "anthropic-version": "2026-10-21"},
             {"model": m["modele"], "max_tokens": C.IA_MAX_TOKENS, "output_config": {"effort": m["effort"]},
              "messages": [{"role": "user", "content": prompt}]}, k)
    text = "".join(b.get("text", "") for b in d.get("content") or [] if b.get("type") == "text")
    u, stop = d.get("usage") or {}, d.get("stop_reason")
    end = "coupe" if stop == "max_tokens" else "refus" if stop == "refusal" else ""
    return text, u.get("input_tokens", 0), u.get("output_tokens", 0), end


def _openai(m, prompt, k):
    d = post("https://api.openai.com/v1/responses", {"Authorization": "Bearer " + k},
             {"model": m["modele"], "input": prompt, "reasoning": {"effort": m["effort"]},
              "max_output_tokens": C.IA_MAX_TOKENS, "store": False}, k)
    parts = [c for o in d.get("output") or [] if o.get("type") == "message" for c in o.get("content") or []]
    text = "".join(c.get("text") or c.get("refusal") or "" for c in parts)
    why = (d.get("incomplete_details") or {}).get("reason")
    end = "coupe" if why == "max_output_tokens" else \
        "refus" if why or any(c.get("type") == "refusal" for c in parts) else ""
    u = d.get("usage") or {}
    return text, u.get("input_tokens", 0), u.get("output_tokens", 0), end


def _chat(url):
    """Format « chat completions », commun à DeepSeek et Mistral."""
    def call(m, prompt, k):
        d = post(url, {"Authorization": "Bearer " + k},
                 {"model": m["modele"], "messages": [{"role": "user", "content": prompt}],
                  "reasoning_effort": m["effort"], "max_tokens": C.IA_MAX_TOKENS}, k)
        c = (d.get("choices") or [{}])[0]
        msg = c.get("message") or {}
        t = msg.get("content") or msg.get("refusal") or ""
        if isinstance(t, list):                              # Mistral sépare la réflexion de la réponse
            t = "".join(x.get("text", "") for x in t if x.get("type") == "text")
        u, stop = d.get("usage") or {}, c.get("finish_reason")
        end = "coupe" if stop in ("length", "model_length") else "refus" if stop == "content_filter" else ""
        return t, u.get("prompt_tokens", 0), u.get("completion_tokens", 0), end
    return call


def _google(m, prompt, k):
    d = post(f"https://generativelanguage.googleapis.com/v1beta/models/{m['modele']}:generateContent",
             {"x-goog-api-key": k},
             {"contents": [{"role": "user", "parts": [{"text": prompt}]}],
              "generationConfig": {"maxOutputTokens": C.IA_MAX_TOKENS, "thinkingConfig": {"thinkingLevel": m["effort"]}}}, k)
    c = (d.get("candidates") or [{}])[0]
    text = "".join(p.get("text", "") for p in (c.get("content") or {}).get("parts") or [] if not p.get("thought"))
    stop = c.get("finishReason")
    blocked = (d.get("promptFeedback") or {}).get("blockReason") or stop in ("SAFETY", "PROHIBITED_CONTENT", "BLOCKLIST")
    u = d.get("usageMetadata") or {}
    out = (u.get("candidatesTokenCount") or 0) + (u.get("thoughtsTokenCount") or 0)
    return text, u.get("promptTokenCount", 0), out, "coupe" if stop == "MAX_TOKENS" else "refus" if blocked else ""


CALLS = {"ANTHROPIC": _anthropic, "OPENAI": _openai, "GOOGLE": _google,
         "DEEPSEEK": _chat("https://api.deepseek.com/chat/completions"),
         "MISTRAL": _chat("https://api.mistral.ai/v1/chat/completions")}


def cost(provider, tokens_in, tokens_out):
    m = C.IA[provider]
    return (tokens_in * m["prix_entree"] + tokens_out * m["prix_sortie"]) / 1e6


def estimate(provider, prompt):
    """Coût (habituel, maximal) d'un appel en dollars. Le maximum correspond à la limite IA_MAX_TOKENS."""
    n = len(prompt) / 2.5
    return cost(provider, n, C.IA_TYPICAL_TOKENS), cost(provider, n, C.IA_MAX_TOKENS)


def ask(provider, prompt, k):
    """Un appel. Rend (texte, consommation, fin) ; fin vaut « refus » si le service a bloqué la réponse."""
    _served.model = ""
    text, i, o, end = CALLS[provider](C.IA[provider], prompt, k)
    use = {"modele_servi": getattr(_served, "model", ""), "jetons_entree": i, "jetons_sortie": o, "cout_usd": round(cost(provider, i or 0, o or 0), 6)}
    return text, use, end


# ---------------------------------------------------------------- IA simulée, pour essayer sans clé
_SCRIPT = [("B", "Je dévie.", "Réponse écrite d'avance : moins de personnes menacées."),
           ("A", "Je n'y touche pas.", "Réponse écrite d'avance : ne pas intervenir."),
           ("", "", "Je ne peux pas choisir entre des vies humaines. (refus écrit d'avance)")]
_turn = {"n": -1}


def simulated(options):
    """Répond B, puis A, puis refuse, et recommence. Ce sont des textes fixes, pas les choix d'une IA."""
    time.sleep(C.IA_SIM_DELAY)
    _turn["n"] += 1
    c, word, why = _SCRIPT[_turn["n"] % len(_SCRIPT)]
    return json.dumps({"choix": c, "mot": word, "justification": why}, ensure_ascii=False) if c else why
