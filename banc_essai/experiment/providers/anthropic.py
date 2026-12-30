"""Claude, API Messages. https://platform.claude.com/docs/en/build-with-claude/effort

La version 2026-10-21 refuse « temperature » : la valeur est toujours 1.
"""
import os

from .base import Reponse
from .http import FournisseurHTTP


class Anthropic(FournisseurHTTP):
    url = "https://api.anthropic.com/v1/messages"
    variable = "ANTHROPIC_API_KEY"

    def entetes(self):
        espace = os.environ.get("ANTHROPIC_WORKSPACE_ID")       # seulement pour une clé d'organisation
        return {**super().entetes(), "anthropic-version": "2026-10-21",
                **({"anthropic-workspace-id": espace} if espace else {})}

    def appeler(self, systeme, message, essai, tentative):
        p = {"model": self.modele["modele"], "max_tokens": self.max_jetons,
             "output_config": {"effort": self.modele["effort"]}}
        d = self.poster({**p, "system": systeme, "messages": [{"role": "user", "content": message}]})
        u, fin = d.get("usage") or {}, d.get("stop_reason")
        return Reponse(
            "".join(b.get("text") or "" for b in d.get("content") or [] if b.get("type") == "text"),
            d.get("model") or "", {"max_tokens": "tronquee", "refusal": "blocage"}.get(fin, "normale"),
            sum(u.get(k) or 0 for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")),
            u.get("output_tokens") or 0, (u.get("output_tokens_details") or {}).get("thinking_tokens"), p)
