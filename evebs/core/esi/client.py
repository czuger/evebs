"""Compatibility imports for the EVE API client."""

from evebs.core.esi.esi_client import ESI_BASE, EVE_TOKEN_URL, EsiClient
from evebs.core.esi.esi_client import requests as requests

__all__ = ['EsiClient', 'ESI_BASE', 'EVE_TOKEN_URL']
