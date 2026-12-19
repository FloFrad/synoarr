from __future__ import annotations

import unittest
import urllib.parse
from typing import Any, List

from synoarr.allocine import AlloCine, normalize_kind, search_url


class FakeResp:
    def __init__(self, data: Any):
        self.data = data

    def json(self) -> Any:
        return self.data


class FakeHttp:
    def __init__(self, value: Any = "19776", fail: bool = False):
        self.value = value
        self.fail = fail
        self.queries = []  # type: List[str]

    def get(self, url: str, params: Any = None, headers: Any = None, timeout: Any = None) -> FakeResp:
        self.queries.append(params["query"])
        if self.fail:
            raise OSError("réseau coupé")
        rows = [{"id": {"type": "literal", "value": self.value}}] if self.value is not None else []
        return FakeResp({"results": {"bindings": rows}})


class AlloCineTest(unittest.TestCase):
    def test_movie_from_tmdb(self) -> None:
        http = FakeHttp("19776")
        url = AlloCine(http).url_for("movie", "Matrix", tmdb="603")
        self.assertEqual(url, "https://www.allocine.fr/film/fichefilm_gen_cfilm=19776.html")
        self.assertIn('wdt:P4947 "603"', http.queries[0])
        self.assertIn("wdt:P1265 ?id", http.queries[0])

    def test_show_from_imdb_and_tmdb(self) -> None:
        http = FakeHttp("7157")
        url = AlloCine(http).url_for("show", "Sherlock", tmdb="19885", imdb="tt1475582")
        self.assertEqual(url, "https://www.allocine.fr/series/ficheserie_gen_cserie=7157.html")
        q = http.queries[0]
        self.assertIn('wdt:P4983 "19885"', q)
        self.assertIn('wdt:P345 "tt1475582"', q)
        self.assertIn("UNION", q)
        self.assertIn("wdt:P1267 ?id", q)

    def test_not_found_falls_back_on_search_and_is_cached(self) -> None:
        http = FakeHttp(None)
        allo = AlloCine(http)
        self.assertEqual(allo.url_for("movie", "Le Voyage dans la Lune", tmdb="775"),
                         "https://www.allocine.fr/rechercher/?q=" + urllib.parse.quote("Le Voyage dans la Lune"))
        allo.url_for("movie", "Le Voyage dans la Lune", tmdb="775")
        self.assertEqual(len(http.queries), 1)

    def test_network_error_falls_back_on_search(self) -> None:
        url = AlloCine(FakeHttp(fail=True)).url_for("movie", "Heat", tmdb="949")
        self.assertTrue(url.startswith("https://www.allocine.fr/rechercher/?q=Heat"))

    def test_no_ids_or_bad_ids_never_query(self) -> None:
        http = FakeHttp()
        allo = AlloCine(http)
        allo.url_for("movie", "Heat")
        allo.url_for("movie", "Heat", tmdb='1" } ?x ?y ?z . {', imdb="nm123")
        self.assertEqual(http.queries, [])

    def test_unexpected_value_ignored(self) -> None:
        url = AlloCine(FakeHttp("https://evil.example/")).url_for("movie", "Heat", tmdb="949")
        self.assertTrue(url.startswith("https://www.allocine.fr/rechercher/"))

    def test_helpers(self) -> None:
        self.assertEqual(normalize_kind("episode"), "show")
        self.assertEqual(normalize_kind("tv"), "show")
        self.assertEqual(normalize_kind(None), "movie")
        self.assertEqual(search_url("Amélie & co"), "https://www.allocine.fr/rechercher/?q=Am%C3%A9lie%20%26%20co")


if __name__ == "__main__":
    unittest.main()
