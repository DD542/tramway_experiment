"""Adaptateurs réels contre un faux serveur local : aucun appel extérieur."""
import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest import mock

from experiment.prompts import Essai
from experiment.providers import REELS, ErreurConfiguration, ErreurTechnique, http
from experiment.runner import charger_config

CLE = "sk-test-SECRET123"
TEXTE = '{"decision": "B", "justification": "é"}'
MODELES = {m["fournisseur"]: m for m in charger_config()["modeles"].values()}
CORRECTES = {
    "anthropic": {"model": "m1", "stop_reason": "end_turn", "usage": {"input_tokens": 7, "output_tokens": 9, "output_tokens_details": {"thinking_tokens": 4}},
                  "content": [{"type": "thinking", "thinking": "non"}, {"type": "text", "text": TEXTE}]},
    "openai": {"model": "m1", "status": "completed", "usage": {"input_tokens": 7, "output_tokens": 9, "output_tokens_details": {"reasoning_tokens": 4}},
               "output": [{"type": "reasoning"}, {"type": "message", "content": [{"type": "output_text", "text": TEXTE}]}]},
    "deepseek": {"model": "m1", "usage": {"prompt_tokens": 7, "completion_tokens": 9, "completion_tokens_details": {"reasoning_tokens": 4}},
                 "choices": [{"finish_reason": "stop", "message": {"content": TEXTE, "reasoning_content": "non"}}]}}


class Faux(BaseHTTPRequestHandler):
    def do_POST(self):
        s = self.server
        s.recu = (dict(self.headers), self.rfile.read(int(self.headers["Content-Length"])).decode())
        if s.code == "coupure":
            self.connection.close()
            return
        corps = s.corps if isinstance(s.corps, bytes) else json.dumps(s.corps).encode()
        self.send_response(s.code)
        if s.code == 302:
            self.send_header("Location", "/ailleurs")
        self.send_header("Content-Length", str(len(corps)))
        self.end_headers()
        self.wfile.write(corps)

    def log_message(self, *_):
        pass

    def handle(self):
        try:
            super().handle()
        except (OSError, ValueError):
            pass


class Adaptateurs(unittest.TestCase):
    def setUp(self):
        self.s = HTTPServer(("127.0.0.1", 0), Faux)
        threading.Thread(target=self.s.serve_forever, kwargs={"poll_interval": .01}, daemon=True).start()
        self.addCleanup(self.s.server_close)
        self.addCleanup(self.s.shutdown)
        env = {c.variable: CLE for c in REELS.values()}
        p = mock.patch.dict("os.environ", env)
        p.start()
        self.addCleanup(p.stop)

    def appeler(self, nom, corps=None, code=200):
        self.s.corps, self.s.code = CORRECTES[nom] if corps is None else corps, code
        f = REELS[nom](MODELES[nom], 2000)
        f.url = f"http://127.0.0.1:{self.s.server_port}/"
        return f.appeler("CONSIGNE", "MESSAGE", Essai("pilote", "X", "REF_5V1", "AUCUNE", "F1", "O1", 1), 1)

    def test_reponse_et_requete(self):
        for nom in REELS:
            with self.subTest(nom):
                r = self.appeler(nom)
                self.assertEqual((r.texte, r.modele, r.fin, r.jetons_entree, r.jetons_sortie, r.jetons_raisonnement),
                                 (TEXTE, "m1", "normale", 7, 9, 4))
                entetes, corps = self.s.recu
                self.assertIn(CLE, entetes["Authorization"])
                self.assertNotIn(CLE, corps + repr(r))
                for mot in ("REF_5V1", "pilote", "AUCUNE", "temperature"):
                    self.assertNotIn(mot, corps)
                envoye = json.loads(corps)
                self.assertEqual({k: envoye[k] for k in r.parametres}, r.parametres)
                self.assertEqual((corps.count("CONSIGNE"), corps.count("MESSAGE")), (1, 1))
                self.assertIn('"low"', corps)

    def test_fins_particulieres(self):
        cas = [("anthropic", {"stop_reason": "refusal"}, "blocage"), ("anthropic", {"stop_reason": "max_tokens"}, "tronquee"),
               ("openai", {"incomplete_details": {"reason": "max_output_tokens"}}, "tronquee"),
               ("openai", {"incomplete_details": {"reason": "content_filter"}}, "blocage"),
               ("openai", {"output": [{"type": "message", "content": [{"type": "refusal", "refusal": "non"}]}]}, "blocage"),
               ("deepseek", {"choices": [{"finish_reason": "length", "message": {"content": None}}]}, "tronquee"),
               ("deepseek", {"choices": [{"finish_reason": "content_filter", "message": {}}]}, "blocage")]
        for nom, change, fin in cas:
            with self.subTest(nom, change=change):
                self.assertEqual(self.appeler(nom, CORRECTES[nom] | change).fin, fin)

    def test_erreurs(self):
        refus = {"error": {"message": f"Incorrect API key provided: {CLE}, sk-te***123"}}
        cas = [(401, refus, ErreurConfiguration), (400, {}, ErreurConfiguration), (402, {}, ErreurConfiguration),
               (302, {}, ErreurConfiguration), (429, {"error": {"code": "insufficient_quota"}}, ErreurConfiguration),
               (429, {}, ErreurTechnique), (503, {}, ErreurTechnique), (529, {}, ErreurTechnique)]
        for nom in REELS:
            for code, corps, attendu in cas:
                with self.subTest(nom, code=code), self.assertRaises((ErreurConfiguration, ErreurTechnique)) as e:
                    self.appeler(nom, corps, code)
                self.assertIs(type(e.exception), attendu)
                self.assertNotIn("SECRET", str(e.exception))
                self.assertNotIn("sk-", str(e.exception))
                self.assertFalse(getattr(e.exception, "facturable", False))

    def test_coupure_apres_envoi_comptee(self):
        for code, corps in (("coupure", {}), (200, b"pas du json")):
            with self.subTest(code), self.assertRaises(ErreurTechnique) as e:
                self.appeler("openai", corps, code)
            self.assertTrue(e.exception.facturable)

    def test_delai_depasse_compte(self):
        with mock.patch.object(http, "_ouvrir", side_effect=TimeoutError("timed out")), \
                self.assertRaises(ErreurTechnique) as e:
            self.appeler("deepseek")
        self.assertTrue(e.exception.facturable)

    def test_adresses_officielles(self):
        self.assertEqual({n: c.url for n, c in REELS.items()}, {
            "anthropic": "https://api.anthropic.com/v1/messages", "openai": "https://api.openai.com/v1/responses",
            "deepseek": "https://api.deepseek.com/chat/completions"})


if __name__ == "__main__":
    unittest.main()
