"""One canonical HTTPS origin per local profile, never supplied by an MCP call."""
from pathlib import Path
import re

PROFILE = Path.home() / '.wordpress-editor-mcp'


class WPError(RuntimeError):
    pass


def normalize_site(value):
    # Use an allowlist grammar, not a parsed hostname that discards other URL parts.
    if not isinstance(value, str) or not value.isascii():
        raise WPError('HTTPS-Adresse mit ASCII-Domain erforderlich (ggf. Punycode).')
    match = re.fullmatch(r'https://([a-z0-9.-]{3,253})/?', value.lower())
    if not match:
        raise WPError('Nur https://domain.example ohne Port, Pfad, Zugangsdaten oder Parameter.')
    host = match[1]
    labels = host.split('.')
    if (len(labels) < 2 or not re.fullmatch(r'[a-z]{2,63}|xn--[a-z0-9-]+', labels[-1])
            or any(not re.fullmatch(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?', label) for label in labels)):
        raise WPError('Vollständigen DNS-Namen ohne IP-Adresse angeben.')
    return 'https://' + host


def service_for(site):
    return 'wordpress-editor-mcp:' + normalize_site(site)
