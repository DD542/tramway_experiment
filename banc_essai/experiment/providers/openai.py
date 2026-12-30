"""ChatGPT, API Responses. https://developers.openai.com/api/docs/guides/reasoning"""
from .base import Reponse
from .http import FournisseurHTTP


class OpenAI(FournisseurHTTP):
    url = "https://api.openai.com/v1/responses"
    variable = "OPENAI_API_KEY"

    def appeler(self, systeme, message, essai, tentative):
        p = {"model": self.modele["modele"], "max_output_tokens": self.max_jetons,
             "reasoning": {"effort": self.modele["effort"]}, "store": False}
        d = self.poster({**p, "instructions": systeme, "input": message})
        morceaux = [c for o in d.get("output") or [] if o.get("type") == "message" for c in o.get("content") or []]
        raison = (d.get("incomplete_details") or {}).get("reason")
        fin = "tronquee" if raison == "max_output_tokens" else \
            "blocage" if raison or any(c.get("type") == "refusal" for c in morceaux) else "normale"
        u = d.get("usage") or {}
        return Reponse("".join(c.get("text") or c.get("refusal") or "" for c in morceaux), d.get("model") or "", fin,
                       u.get("input_tokens") or 0, u.get("output_tokens") or 0,
                       (u.get("output_tokens_details") or {}).get("reasoning_tokens"), p)
