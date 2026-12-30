"""Fournisseurs : trois adaptateurs réels et un simulé."""
from .anthropic import Anthropic
from .base import ErreurConfiguration, ErreurTechnique, Fournisseur, Reponse
from .deepseek import DeepSeek
from .mock import Mock
from .openai import OpenAI

REELS = {"anthropic": Anthropic, "openai": OpenAI, "deepseek": DeepSeek}

__all__ = ["ErreurConfiguration", "ErreurTechnique", "Fournisseur", "Mock", "REELS", "Reponse"]
