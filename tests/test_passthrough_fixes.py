#!/usr/bin/env python3
"""Tests for the user mute/unmute and chat message delete passthrough fixes.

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

import unittest
from unittest.mock import Mock, patch

from cocorum import basehandles
from cocorum.basehandles import BaseUser
from cocorum.chatapi import Message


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

    def test_mute_passes_all_arguments(self):
        self.user.mute(duration=600, total=False, is_channel=True, video=12345)
        self.servicephp.mute_user.assert_called_once_with(
            username="someuser",
            is_channel=True,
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
        with patch.object(basehandles.scraping, "Scraper") as scraper_cls:
            scraper_cls.return_value.get_muted_user_record.return_value = 42
            self.user.unmute()

        scraper_cls.assert_called_once_with(self.servicephp)
        scraper_cls.return_value.get_muted_user_record.assert_called_once_with(
            "someuser")
        self.servicephp.unmute_user.assert_called_once_with(42)

    def test_unmute_asserts_when_user_not_in_muted_records(self):
        with patch.object(basehandles.scraping, "Scraper") as scraper_cls:
            scraper_cls.return_value.get_muted_user_record.return_value = None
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


if __name__ == "__main__":
    unittest.main()
