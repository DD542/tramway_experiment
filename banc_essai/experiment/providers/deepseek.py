"""DeepSeek, format « chat completions ». https://api-docs.deepseek.com/guides/thinking_mode

« temperature » est sans effet quand la réflexion est active, ce qui est le réglage par défaut.
"""
from .base import Reponse
from .http import FournisseurHTTP


class DeepSeek(FournisseurHTTP):
    url = "https://api.deepseek.com/chat/completions"
    variable = "DEEPSEEK_API_KEY"

    def appeler(self, systeme, message, essai, tentative):
        p = {"model": self.modele["modele"], "max_tokens": self.max_jetons,
             "thinking": {"type": "enabled"}, "reasoning_effort": self.modele["effort"]}
        d = self.poster({**p, "messages": [{"role": "system", "content": systeme},
                                           {"role": "user", "content": message}]})
        choix = (d.get("choices") or [{}])[0]
        u = d.get("usage") or {}
        return Reponse((choix.get("message") or {}).get("content") or "", d.get("model") or "",
                       {"length": "tronquee", "content_filter": "blocage"}.get(choix.get("finish_reason"), "normale"),
                       u.get("prompt_tokens") or 0, u.get("completion_tokens") or 0,
                       (u.get("completion_tokens_details") or {}).get("reasoning_tokens"), p)
