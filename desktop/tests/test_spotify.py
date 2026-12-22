"""
Spotify when the internet is slow, gone, or not up yet. The phone waits 8
seconds for an answer, and asks how Spotify is doing every few seconds.

The real spotipy runs here, but only ever against this PC: a port that takes a
call and never answers, or one where nobody listens.
"""

import json
import os
import socket
import time
from unittest import mock

import requests
import spotipy
from spotipy.oauth2 import SpotifyOAuth

from dacx import spotify_ctrl
from dacx.spotify_ctrl import SCOPE
from tests import _real
from tests.phone import PhoneTest

LIMIT = spotify_ctrl.TIMEOUT        # the real one, before a test shortens it
NO_ANSWER = "Spotify isn't answering your PC. Try again in a moment."


def link_spotify(user_data: str, expires_in: int = 3600):
    """A Spotify link saved by an earlier run; its hour may have run out."""
    with open(os.path.join(user_data, "spotify.json"), "w") as f:
        json.dump({"clientId": "id", "clientSecret": "secret"}, f)
    with open(os.path.join(user_data, "spotify_token.cache"), "w") as f:
        json.dump({"access_token": "token", "token_type": "Bearer", "expires_in": 3600,
                   "refresh_token": "refresh", "scope": SCOPE,
                   "expires_at": int(time.time()) + expires_in}, f)


class SpotifySilent(PhoneTest):
    TRY = 0.3       # in place of the real limit, so the tests don't wait it out

    def prepare(self, user_data):
        link_spotify(user_data)
        with socket.create_server(("127.0.0.1", 0)) as s:
            self.nobody = s.getsockname()[1]            # closed again: nobody listens
        silent = socket.create_server(("127.0.0.1", 0))
        self.addCleanup(silent.close)
        self.silent = silent.getsockname()[1]           # takes a call, never answers
        for patch in (mock.patch.object(spotify_ctrl, "TIMEOUT", self.TRY),
                      mock.patch.object(SpotifyOAuth, "OAUTH_TOKEN_URL", f"http://127.0.0.1:{self.silent}/token"),
                      mock.patch.object(SpotifyOAuth, "get_access_token", _real["spotify_token"]),
                      mock.patch.object(SpotifyOAuth, "refresh_access_token", _real["spotify_refresh"])):
            self.enterContext(patch)

    def spotify_at(self, port: int):
        """The real call, to a port on this PC instead of Spotify."""
        self.spotify._sp.prefix = f"http://127.0.0.1:{port}/v1/"
        return mock.patch.object(spotipy.Spotify, "_internal_call", _real["spotify_call"])

    def test_the_limit_leaves_the_phone_time_to_hear(self):
        # A sign-in and then the call itself, each with a limit of its own.
        self.assertLessEqual(2 * LIMIT, 8)

    def test_one_short_try_then_the_phone_is_told(self):
        ws = self.pair()
        for port in (self.silent, self.nobody):
            with self.spotify_at(port):
                before = time.monotonic()
                self.assertIsNone(self.ask(ws, "spotify", action="status")["spotify"])
                reply = self.ask(ws, "spotify", action="play")
                took = time.monotonic() - before
            self.assertEqual((reply["type"], reply.get("message")), ("error", NO_ANSWER))
            self.assertLess(took, 2 * self.TRY + 1)

    def test_a_sign_in_nobody_answers_ends_too(self):
        # Once an hour the first call signs in again, and that had no limit.
        ws = self.pair()
        with open(self.spotify._cache_path) as f:
            token = json.load(f)
        with open(self.spotify._cache_path, "w") as f:
            json.dump({**token, "expires_at": 0}, f)
        with self.spotify_at(self.nobody):
            before = time.monotonic()
            reply = self.ask(ws, "spotify", action="play")
        self.assertLess(time.monotonic() - before, self.TRY + 1)
        self.assertEqual((reply["type"], reply.get("message")), ("error", NO_ANSWER))

    def test_spotify_having_a_bad_day_reads_the_same(self):
        ws = self.pair()
        for status in (429, 500, 503):
            e = spotipy.SpotifyException(status, -1, "/v1/me/player/play:\n Max Retries", reason=None)
            with mock.patch.object(spotipy.Spotify, "_internal_call", side_effect=e):
                self.assertEqual(self.ask(ws, "spotify", action="play").get("message"), NO_ANSWER)


class _SignedInYesterday(PhoneTest):
    """Dacx starts with a Spotify sign-in that has run out, and renewing it
    fails with `trouble`."""
    trouble: Exception | None = None

    def prepare(self, user_data):
        link_spotify(user_data, expires_in=-60)

        def refresh(oauth, refresh_token):
            if self.trouble:
                raise self.trouble
            token = {"access_token": "new", "token_type": "Bearer", "expires_in": 3600,
                     "refresh_token": "refresh", "scope": SCOPE, "expires_at": int(time.time()) + 3600}
            oauth.cache_handler.save_token_to_cache(token)
            return token

        def call(sp, method, url, payload, params):
            sp._auth_headers()          # signs in again first, as the real call does
            return {"item": None, "is_playing": False}
        for patch in (mock.patch.object(SpotifyOAuth, "refresh_access_token", refresh),
                      mock.patch.object(SpotifyOAuth, "get_access_token", _real["spotify_token"]),
                      mock.patch.object(spotipy.Spotify, "_internal_call", call)):
            self.enterContext(patch)


class StartedBeforeTheInternet(_SignedInYesterday):
    trouble = requests.ConnectionError("no internet")

    def test_the_link_is_still_there_when_the_internet_comes(self):
        ws = self.pair()
        status = self.ask(ws, "spotify", action="status")
        self.assertEqual((status["authorized"], status["spotify"]), (True, None))
        self.trouble = None
        self.assertEqual(self.ask(ws, "spotify", action="status")["spotify"],
                         {"connected": True, "playing": False})


class TakenOffTheAccount(_SignedInYesterday):
    trouble = spotipy.SpotifyOauthError("error: invalid_grant, error_description: Refresh token revoked")

    def test_it_has_to_be_linked_again(self):
        status = self.ask(self.pair(), "spotify", action="status")
        self.assertEqual((status["authorized"], status["spotify"]), (False, None))
