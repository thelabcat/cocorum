#!/usr/bin/env python3
"""Tests for the user mute/unmute and chat message delete passthrough fixes,
and for the shared ServicePHP scraper.

These tests use stub objects only, so nothing is sent to Rumble.

Copyright 2026 Wilbur Jaywright d.b.a. Marswide BGL.

Licensed under the Apache License, Version 2.0 (the "License");
you may not use this file except in compliance with the License.
You may obtain a copy of the License at

    http://www.apache.org/licenses/LICENSE-2.0

Unless required by applicable law or agreed to in writing, software
distributed under the License is distributed on an "AS IS" BASIS,
WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
See the License for the specific language governing permissions and
limitations under the License.

S.D.G.
"""

import socket
import unittest
from unittest.mock import Mock, patch

import requests
import urllib3

from cocorum.basehandles import BaseUser
from cocorum.chatapi import ChatAPI, Message
from cocorum.scraping import Scraper
from cocorum.servicephp import ServicePHP
from cocorum.uploadphp import UploadPHP


class StubUser(BaseUser):
    """A BaseUser with just the attributes mute and unmute use"""

    def __init__(self, username, servicephp):
        self.username = username
        self.servicephp = servicephp


class StubServicePHP:
    """Stands in for ServicePHP and records the moderation calls"""

    def __init__(self):
        self.mute_user = Mock()
        self.unmute_user = Mock()
        self.scraper = Mock()


class BaseUserMuteTests(unittest.TestCase):
    def setUp(self):
        self.servicephp = StubServicePHP()
        self.user = StubUser("someuser", self.servicephp)

    def test_mute_calls_mute_user_with_defaults(self):
        self.user.mute()
        self.servicephp.mute_user.assert_called_once_with(
            username="someuser",
            is_channel=False,
            video=None,
            duration=None,
            total=False,
        )

    def test_mute_passes_duration_total_and_video(self):
        self.user.mute(duration=600, total=False, video=12345)
        self.servicephp.mute_user.assert_called_once_with(
            username="someuser",
            is_channel=False,
            video=12345,
            duration=600,
            total=False,
        )

    def test_mute_keeps_positional_duration_and_total(self):
        self.user.mute(300, True)
        self.servicephp.mute_user.assert_called_once_with(
            username="someuser",
            is_channel=False,
            video=None,
            duration=300,
            total=True,
        )


class BaseUserUnmuteTests(unittest.TestCase):
    def setUp(self):
        self.servicephp = StubServicePHP()
        self.user = StubUser("someuser", self.servicephp)

    def test_unmute_looks_up_record_and_unmutes_it(self):
        self.servicephp.scraper.get_muted_user_record.return_value = 42
        self.user.unmute()

        self.servicephp.scraper.get_muted_user_record.assert_called_once_with(
            "someuser")
        self.servicephp.unmute_user.assert_called_once_with(42)

    def test_unmute_asserts_when_user_not_in_muted_records(self):
        self.servicephp.scraper.get_muted_user_record.return_value = None
        with self.assertRaises(AssertionError):
            self.user.unmute()

        self.servicephp.unmute_user.assert_not_called()


class MessageDeleteTests(unittest.TestCase):
    def test_delete_calls_chat_delete_message_with_self(self):
        message = Message.__new__(Message)
        message.chat = Mock()
        message.chat.delete_message.return_value = True

        self.assertTrue(message.delete())
        message.chat.delete_message.assert_called_once_with(message)


class NoNetwork:
    """Patch every way a request could leave, and record any attempt"""

    def __init__(self):
        self.attempts = []
        self._patchers = []
        self.targets = [
            (socket, "create_connection"),
            (socket, "getaddrinfo"),
            (socket.socket, "connect"),
            (requests, "request"),
            (requests.Session, "request"),
            (requests.Session, "send"),
            (urllib3.PoolManager, "urlopen"),
            (urllib3.HTTPConnectionPool, "urlopen"),
            (urllib3.HTTPSConnectionPool, "urlopen"),
        ]

    def __enter__(self):
        for obj, name in self.targets:
            patcher = patch.object(
                obj, name, side_effect=AssertionError(
                    f"Unexpected network request via {name}"))
            mock = patcher.start()
            self._patchers.append((patcher, name, mock))
        return self

    def __exit__(self, *exc):
        for patcher, name, mock in reversed(self._patchers):
            self.attempts.extend([name] * mock.call_count)
            patcher.stop()
        return False



class SharedScraperTests(unittest.TestCase):
    def test_servicephp_scraper_is_created_once_without_network(self):
        with NoNetwork() as net:
            servicephp = ServicePHP(username="someuser")
            self.assertIsNone(servicephp._scraper)

            scraper = servicephp.scraper
            self.assertIsInstance(scraper, Scraper)
            self.assertIs(scraper.servicephp, servicephp)
            self.assertIs(servicephp.scraper, scraper)

        self.assertEqual(net.attempts, [])

    def test_chatapi_without_servicephp_has_no_scraper(self):
        chat = ChatAPI.__new__(ChatAPI)
        chat.servicephp = None
        self.assertIsNone(chat.scraper)

    def test_chatapi_scraper_is_the_servicephp_scraper(self):
        with NoNetwork() as net:
            servicephp = ServicePHP(username="someuser")
            # ChatAPI.__init__ opens the SSE chat stream, so skip it here
            chat = ChatAPI.__new__(ChatAPI)
            chat.servicephp = servicephp
            self.assertIs(chat.scraper, servicephp.scraper)

        self.assertEqual(net.attempts, [])

    def test_baseuser_unmute_uses_the_servicephp_scraper(self):
        with NoNetwork() as net:
            servicephp = ServicePHP(username="someuser")
            servicephp.unmute_user = Mock()
            user = StubUser("otheruser", servicephp)
            with patch.object(
                Scraper, "get_muted_user_record", return_value=42
            ) as lookup:
                user.unmute()

        lookup.assert_called_once_with("otheruser")
        servicephp.unmute_user.assert_called_once_with(42)
        self.assertEqual(net.attempts, [])


class UploadPHPSharedScraperTests(unittest.TestCase):
    def test_uploadphp_uses_the_servicephp_scraper(self):
        with NoNetwork() as net:
            servicephp = ServicePHP(username="someuser")
            # UploadPHP.__init__ scrapes channels and categories, so stub those
            with patch.object(
                Scraper, "get_channels", return_value=[]
            ) as channels, patch.object(
                Scraper, "get_categories", return_value=({}, {})
            ) as categories:
                upload = UploadPHP(servicephp)

        channels.assert_called_once_with()
        categories.assert_called_once_with()
        self.assertIsInstance(upload.scraper, Scraper)
        self.assertIs(upload.scraper, servicephp.scraper)
        self.assertEqual(net.attempts, [])


class MuteRequiresVideoTests(unittest.TestCase):
    def setUp(self):
        self.servicephp = ServicePHP(username="someuser")
        self.servicephp.sphp_request = Mock()

    def test_mute_user_raises_when_single_video_mute_has_no_video(self):
        with self.assertRaises(ValueError):
            self.servicephp.mute_user("someuser")

        self.servicephp.sphp_request.assert_not_called()

    def test_mute_user_allows_total_mute_without_video(self):
        self.servicephp.mute_user("someuser", total=True)
        self.servicephp.sphp_request.assert_called_once()

    def test_mute_user_allows_single_video_mute_with_video(self):
        self.servicephp.mute_user("someuser", video=12345)
        self.servicephp.sphp_request.assert_called_once()

    def test_baseuser_mute_without_video_raises(self):
        user = StubUser("otheruser", self.servicephp)
        with self.assertRaises(ValueError):
            user.mute()

        self.servicephp.sphp_request.assert_not_called()

    def test_chatapi_mute_user_passes_stream_id_and_does_not_raise(self):
        chat = ChatAPI.__new__(ChatAPI)
        chat.servicephp = self.servicephp
        chat.stream_id = "abc"

        with patch.object(ChatAPI, "logged_in", True):
            chat.mute_user("otheruser")

        self.servicephp.sphp_request.assert_called_once()
        data = self.servicephp.sphp_request.call_args.kwargs["data"]
        self.assertIsNotNone(data["video"])


if __name__ == "__main__":
    unittest.main()
