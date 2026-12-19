"""AlloCiné links for movies and shows.

AlloCiné has no public API. Its film / series ids are taken from Wikidata (AlloCiné film ID P1265, series ID
P1267), found from the TMDb id (P4947 movie, P4983 TV series) or the IMDb id (P345). The lookup is done only when
the user clicks a link (web UI route /api/allocine), cached in memory; when no id is found, or Wikidata cannot be
reached, the link falls back on an AlloCiné search for the title. Never raises.
"""
from __future__ import annotations

import logging
import re
import threading
import time
import urllib.parse
from typing import Any, Dict, Optional, Tuple

log = logging.getLogger(__name__)

FILM_URL = "https://www.allocine.fr/film/fichefilm_gen_cfilm=%s.html"
SERIES_URL = "https://www.allocine.fr/series/ficheserie_gen_cserie=%s.html"
SEARCH_URL = "https://www.allocine.fr/rechercher/?q=%s"
WIKIDATA_SPARQL = "https://query.wikidata.org/sparql"

# kind -> (TMDb property, AlloCiné property, AlloCiné page)
PROPS = {
    "movie": ("P4947", "P1265", FILM_URL),
    "show": ("P4983", "P1267", SERIES_URL),
}
_TMDB = re.compile(r"^\d{1,10}\Z")
_IMDB = re.compile(r"^tt\d{5,10}\Z")
_ALLOCINE_ID = re.compile(r"^\d{1,10}\Z")

FOUND_TTL = 30 * 86400.0
NOT_FOUND_TTL = 86400.0
ERROR_TTL = 600.0


def search_url(title: str) -> str:
    return SEARCH_URL % urllib.parse.quote((title or "").strip(), safe="")


def normalize_kind(kind: Any) -> str:
    kind = str(kind or "").strip().lower()
    if kind in ("show", "series", "serie", "tv", "episode"):
        return "show"
    return "movie"


class AlloCine:
    def __init__(self, http: Any, timeout: float = 6.0):
        self.http = http
        self.timeout = timeout
        self._cache = {}  # type: Dict[Tuple[str, str, str], Tuple[float, Optional[str]]]
        self._lock = threading.Lock()

    def url_for(self, kind: Any, title: str = "", tmdb: Any = None, imdb: Any = None) -> str:
        """AlloCiné page of the movie / show, or an AlloCiné search for *title*."""
        return self.lookup(kind, tmdb, imdb) or search_url(title)

    def lookup(self, kind: Any, tmdb: Any = None, imdb: Any = None) -> Optional[str]:
        """URL of the AlloCiné page found through Wikidata, or None."""
        kind = normalize_kind(kind)
        tmdb = str(tmdb or "").strip()
        imdb = str(imdb or "").strip()
        tmdb = tmdb if _TMDB.match(tmdb) else ""
        imdb = imdb if _IMDB.match(imdb) else ""
        if not tmdb and not imdb:
            return None
        key = (kind, tmdb, imdb)
        now = time.time()
        with self._lock:
            hit = self._cache.get(key)
        if hit is not None and hit[0] > now:
            return hit[1]
        try:
            url = self._query(kind, tmdb, imdb)
            ttl = FOUND_TTL if url else NOT_FOUND_TTL
        except Exception as exc:  # network, Wikidata busy, unexpected answer: fall back on a search
            log.info("AlloCiné : Wikidata injoignable (%s), lien vers la recherche AlloCiné", exc)
            url, ttl = None, ERROR_TTL
        with self._lock:
            if len(self._cache) > 5000:
                self._cache.clear()
            self._cache[key] = (now + ttl, url)
        return url

    def _query(self, kind: str, tmdb: str, imdb: str) -> Optional[str]:
        tmdb_prop, allocine_prop, page = PROPS[kind]
        # ids are checked by the regexes above: digits / tt + digits only, safe inside the query
        alts = []
        if tmdb:
            alts.append('{ ?item wdt:%s "%s" . }' % (tmdb_prop, tmdb))
        if imdb:
            alts.append('{ ?item wdt:P345 "%s" . }' % imdb)
        sparql = "SELECT ?id WHERE { %s ?item wdt:%s ?id . } LIMIT 1" % (" UNION ".join(alts), allocine_prop)
        resp = self.http.get(WIKIDATA_SPARQL, params={"query": sparql, "format": "json"},
                             headers={"Accept": "application/sparql-results+json"}, timeout=self.timeout)
        data = resp.json()
        rows = ((data or {}).get("results") or {}).get("bindings") or []
        for row in rows:
            value = str(((row or {}).get("id") or {}).get("value") or "").strip()
            if _ALLOCINE_ID.match(value):
                return page % value
        return None
