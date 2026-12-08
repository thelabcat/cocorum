#!/usr/bin/env python3
"""Internal chat API client

Interface with the Rumble chat API to send and receive messages, etc.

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

S.D.G."""

from __future__ import annotations

import contextlib
import threading
import time
from collections import deque
from typing import Any, Callable, Iterator, Optional, SupportsInt
import json5 as json  # For parsing SSE message data
import requests
import urllib3
from ld_eventsource import SSEClient
from ld_eventsource.actions import Event, Fault
from ld_eventsource.config import ConnectStrategy, ErrorStrategy
from ld_eventsource.errors import HTTPContentTypeError, HTTPStatusError
from .basehandles import *
from .jsonhandles import JSONObj, JSONUserAction
from .servicephp import ServicePHP
from . import scraping
from . import static
from . import utils


class ChatAPIObj(JSONObj):
    """Object in the internal chat API"""

    def __init__(self, jsondata: dict, chat: ChatAPI):
        """Object in the internal chat API

    Args:
        jsondata (dict): The JSON data block for the object
        chat (ChatAPI): Our parent chat API wrapper
        """

        JSONObj.__init__(self, jsondata)
        self.chat: ChatAPI = chat
        """Our parent chat API wrapper"""


class Chatter(JSONUserAction, ChatAPIObj):
    """A user or channel in the internal chat API (abstract)"""

    def __init__(self, jsondata: dict, chat: ChatAPI):
        """A user or channel in the internal chat API (abstract)

        Args:
            jsondata (dict): The JSON data block for the user/channel
            chat (ChatAPI): Our parent chat API wrapper
        """
        ChatAPIObj.__init__(self, jsondata, chat)
        JSONUserAction.__init__(self, jsondata)

    def __repr__(self) -> str:
        """String to represent this object"""
        return f"{type(self).__name__}(username=\"{self.username}\", user_id={self.user_id}, channel_id={self.channel_id})"

    @property
    def link(self) -> str:
        """The user's subpage of Rumble.com"""
        return self["link"]


class User(Chatter, BaseUser):
    """User in the internal chat API"""

    def __init__(self, jsondata: dict, chat: ChatAPI):
        """A user in the internal chat API

    Args:
        jsondata (dict): The JSON data block for the user
        chat (ChatAPI): Our parent chat API wrapper
        """

        Chatter.__init__(self, jsondata, chat)
        self.previous_channel_ids: list[int] = []
        """A list of channels the user has appeared as, including the current one"""

        self._set_channel_id: int = None
        """Channel ID set from message"""

        self.servicephp: Optional[ServicePHP] = self.chat.servicephp
        """Our parent chat API's ServicePHP instance, if it has one"""

    @property
    def user_id(self) -> int:
        """The numeric ID of the user in base 10"""
        return int(self["id"])

    @property
    def channel_id(self) -> int:
        """The numeric channel ID that the user is appearing with in base 10"""

        # Try to get our channel ID from our own JSON (may be deprecated)
        try:
            new = int(self["channel_id"])

        # Rely on messages to have assigned our channel ID
        except KeyError:
            new = self._set_channel_id

        if new not in self.previous_channel_ids:  # Record the appearance of a new chanel appearance, including None
            self.previous_channel_ids.append(new)
        return new

    @property
    def channel_id_b10(self) -> int:
        """The numeric channel ID that the user is appearing with in base 10"""
        return self.channel_id

    @property
    def channel_id_b36(self) -> str:
        """The numeric channel ID that the user is appearing with in base 36"""
        if not self.channel_id:
            return
        return utils.base_10_to_36(self.channel_id)

    @property
    def is_follower(self) -> bool:
        """Is this user following the livestreaming channel?"""
        return self["is_follower"]

    @property
    def color(self) -> tuple[int, int, int]:
        """The color of our username (RGB tuple)"""
        return tuple(int(self["color"][i: i + 2], 16) for i in range(0, 6, 2))

    @property
    def badges(self) -> list[str]:
        """Badges the user has"""
        try:
            return [self.chat.badges[badge_slug] for badge_slug in self["badges"]]

        # User has no badges
        except KeyError:
            return []


class Channel(Chatter):
    """A channel in the SSE chat"""

    def __init__(self, jsondata: dict, chat: ChatAPI):
        """A channel in the internal chat API

    Args:
        jsondata (dict): The JSON data block for the channel
        chat (ChatAPI): Our parent chat API wrapper
        """

        super().__init__(jsondata, chat)

        # Find the user who has this channel
        self.user: Optional[User] = None
        """The user who owns this channel, if we can find them from the chat's user dict"""

        for user in self.chat.users.values():
            if user.channel_id == self.channel_id or self.channel_id in user.previous_channel_ids:
                self.user = user
                break

    @property
    def is_appearing(self) -> bool:
        """Is the user of this channel still appearing as it?"""
        return self.user.channel_id == self.channel_id  # The user channel_id still matches our own

    @property
    def channel_id(self) -> int:
        """The ID of this channel in base 10"""
        return int(self["id"])

    @property
    def channel_id_b10(self) -> int:
        """The ID of this channel in base 10"""
        return self.channel_id

    @property
    def channel_id_b36(self) -> str:
        """The ID of this channel in base 36"""
        return utils.base_10_to_36(self.channel_id)

    @property
    def user_id(self) -> int:
        """The numeric ID of the user of this channel in base 10"""
        return self.user.user_id

    @property
    def user_id_b36(self) -> str:
        """The numeric ID of the user of this channel in base 36"""
        return self.user.user_id_b36

    @property
    def user_id_b10(self) -> int:
        """The numeric ID of the user of this channel in base 10"""
        return self.user.user_id_b10


class UserBadge(ChatAPIObj, BaseUserBadge):
    """A badge of a user"""

    def __init__(self, slug: str, jsondata: dict, chat: ChatAPI):
        """A user badge in the internal chat API

    Args:
        slug (str): The unique identification for this badge
        jsondata (dict): The JSON data block for the user badge
        chat (ChatAPI): Our parent chat API wrapper
        """

        ChatAPIObj.__init__(self, jsondata, chat)
        self.slug: str = slug
        """The unique identification for this badge"""

        self.__icon = None

    @property
    def label(self) -> dict[str, str]:
        """A dictionary of lang:label pairs"""
        return self["label"]

    @property
    def icon_url(self) -> str:
        """The URL of the badge's icon"""
        return static.URI.rumble_base + self["icons"][static.Misc.badge_icon_size]


class GiftPurchaseNotification(ChatAPIObj):
    """A subscription gift under a message"""

    def __init__(self, jsondata: str, message: Message):
        """A subscription gift under a message

    Args:
        jsondata (dict): The JSON data block for the message.
        message (Message): Our parent ChatAPI message
        """

        super().__init__(jsondata, message.chat)
        self.message: Message = message
        """Our parent ChatAPI message"""

    def __repr__(self) -> str:
        """String to represent this object"""
        return f"{type(self).__name__}(purchased_by='{self.purchased_by}', <for ${self.message.amount_cents / 100:.02f}>)"

    @property
    def total_gifts(self) -> int:
        """The number of subscriptions in this gift"""
        return self["total_gifts"]

    @property
    def gift_type(self) -> str:
        """TODO"""
        return self["gift_type"]

    @property
    def video_id(self) -> int:
        """The numeric ID of the stream this gift was sent on, in base 10"""
        return self.chat.stream_id_b10

    @property
    def video_id_b10(self) -> int:
        """The numeric ID of the stream this gift was sent on, in base 10"""
        return self.video_id

    @property
    def video_id_b36(self) -> str:
        """The numeric ID of the stream this gift was sent on, in base 36"""
        return utils.base_10_to_36(self.video_id)

    @property
    def purchased_by(self) -> str:
        """The username of who purchased this gift"""
        return self.message.user.username

    @property
    def creator_user_id(self) -> int:
        """The numeric ID of the user whose stream this gift was given on, in base 10"""
        return self["creator_user_id"]

    @property
    def creator_user_id_b10(self) -> int:
        """The numeric ID of the user whose stream this gift was given on, in base 10"""
        return self.creator_user_id

    @property
    def creator_user_id_b36(self) -> str:
        """The numeric ID of the user whose stream this gift was given on, in base 36"""
        return utils.base_10_to_36(self.creator_user_id)

    @property
    def creator_channel_id(self) -> int:
        """The numeric ID of the channel whose stream this gift was given on, in base 10 (can be zero)"""
        return self["creator_channel_id"] if self["creator_channel_id"] else 0

    @property
    def creator_channel_id_b10(self) -> int:
        """The numeric ID of the channel whose stream this gift was given on, in base 10 (can be zero)"""
        return self.creator_channel_id

    @property
    def creator_channel_id_b36(self) -> str:
        """The numeric ID of the channel whose stream this gift was given on, in base 36 (can be zero)"""
        return utils.base_10_to_36(self.creator_channel_id)


class Message(ChatAPIObj):
    """A single chat message in the internal chat API"""

    def __init__(self, jsondata: dict, chat: ChatAPI):
        """A single chat message in the internal chat API

    Args:
        jsondata (dict): The JSON data block for the message
        chat (ChatAPI): Our parent chat API wrapper
        """

        super().__init__(jsondata, chat)

        # Set the channel ID of our user if we can
        if self.user:
            self.user._set_channel_id = self.channel_id

        self.deleted: bool = False
        """Was this message deleted?"""

    def __eq__(self, other: Any) -> bool:
        """Compare this chat message with another

        Args:
            other (Any): Object to compare to.

        Returns:
            Comparison (bool): Did it fit the criteria?
        """

        if isinstance(other, str):
            return self.text == other

        # Check if the other object's text matches our own, if it has such
        if hasattr(other, "text"):
            # Check if the other object's user ID matches our own, if it has one
            if hasattr(other, "user_id"):
                # Check if the other object is a raid notification, if it says
                if hasattr(other, "raid_notification"):
                    return (self.user_id, self.text, self.raid_notification) == (other.user_id, other.text, other.raid_notification)

                return (self.user_id, self.text) == (other.user_id, other.text)

            # Check if the other object's username matches our own, if it has one
            if hasattr(other, "username"):
                # Check if the other object is a raid notification, if it says
                if hasattr(other, "raid_notification"):
                    return (self.user_id, self.text, self.raid_notification) == (other.user_id, other.text, other.raid_notification)

                return (self.user.username, self.text) == (other.username, other.text)

            # No user identifying attributes, but the text does match
            return self.text == other.text

        return False

    def __str__(self) -> str:
        """The chat message in string form"""
        return self.text

    def __repr__(self) -> str:
        """String to represent this object"""
        return f"{type(self).__name__}(<from '{self.user.username}'>, text=\"{self.text}\")"

    def __int__(self) -> int:
        """The chat message in integer (ID) form"""
        return self.message_id

    @property
    def message_id(self) -> int:
        """The unique numerical ID of the chat message in base 10"""
        return int(self["id"])

    @property
    def message_id_b10(self) -> int:
        """The unique numerical ID of the chat message in base 10"""
        return self.message_id

    @property
    def message_id_b36(self) -> str:
        """The unique numerical ID of the chat message in base 36"""
        return utils.base_10_to_36(self.message_id)

    @property
    def time(self) -> float:
        """The time the message was sent on, in seconds since the Epoch UTC"""
        return utils.parse_timestamp(self["time"])

    @property
    def user_id(self) -> int:
        """The numerical ID of the user who posted the message in base 10"""
        return int(self["user_id"])

    @property
    def user_id_b10(self) -> int:
        """The numeric ID of the user in base 10"""
        return self.user_id

    @property
    def user_id_b36(self) -> str:
        """The numeric ID of the user in base 36"""
        return utils.base_10_to_36(self.user_id)

    @property
    def channel_id(self) -> int | None:
        """The numeric ID of the channel who posted the message, if there is one, in base 10"""
        try:
            # Note: For some reason, channel IDs in messages alone show up as integers in the SSE events
            return int(self["channel_id"])
        except KeyError:  # This user is not appearing as a channel and so has no channel ID
            return None

    @property
    def channel_id_b10(self) -> int | None:
        """The ID of the channel who posted the message, if there is one, in base 10"""
        return self.channel_id

    @property
    def channel_id_b36(self) -> str | None:
        """The ID of the channel who posted the message, if there is one, in base 36"""
        return utils.base_10_to_36(self.channel_id) if self.channel_id else None

    @property
    def text(self) -> str:
        """The text of the message"""
        return self["text"]

    @property
    def user(self) -> User | None:
        """Reference to the user who posted this message, if we can find them"""
        return self.chat.users.get(self.user_id)

    @property
    def channel(self) -> Channel | None:
        """Reference to the channel that posted this message, if there was one and we can find it"""
        if not self.channel_id:
            return None

        return self.chat.channels.get(self.channel_id)

    @property
    def is_rant(self) -> bool:
        """Is this message a rant?"""
        return "rant" in self._jsondata

    @property
    def rant_price_cents(self) -> int:
        """The price of the rant, returns 0 if message is not a rant"""
        if not self.is_rant:
            return 0
        return self["rant"]["price_cents"]

    @property
    def rant_duration(self) -> float:
        """The duration the rant will show for, returns 0 if message is not a rant"""
        if not self.is_rant:
            return 0
        return self["rant"]["duration"]

    @property
    def rant_expires_on(self) -> float:
        """When the rant expires, returns message creation time if message is not a rant"""
        if not self.is_rant:
            return self.time
        return utils.parse_timestamp(self["rant"]["expires_on"])

    @property
    def raid_notification(self) -> dict | False:
        """Are we a raid notification? Returns associated JSON data if yes, False if no"""
        return self.get("raid_notification", False)

    @property
    def gift_purchase_notification(self) -> GiftPurchaseNotification | False:
        """Are we a gifted subs notification? Returns JSON wrapper if yes, False if no

    Returns:
        Data (GiftPurchaseNotification | bool): A simple container for the data, or False"""

        if self.get("gift_purchase_notification"):
            return GiftPurchaseNotification(self["gift_purchase_notification"], self)

        return False

    def delete(self) -> bool:
        """Delete this message from the chat"""
        return self.chat.delete_message(self)

    def pin(self):
        """Pin this message"""
        return self.chat.pin_message(self)

    def unpin(self):
        """Unpin this message if it was pinned"""
        return self.chat.unpin_message(self)


class ChatClosed(Exception):
    """The livestream chat is not open.

    Raised when constructing `ChatAPI` against a chat Rumble has already ended
    (HTTP 204). `get_message()` does not raise this; it returns None.
    """


def _is_timeout(error: BaseException | None) -> bool:
    """True when `error` is a socket or urllib3 timeout, including a wrapped one."""

    if error is None:
        return False
    if isinstance(error, (TimeoutError, urllib3.exceptions.TimeoutError)):
        return True
    reason = getattr(error, "reason", None)
    if isinstance(reason, BaseException) and reason is not error:
        return _is_timeout(reason)
    return False


def _rumble_sse_error_action(
    error: Optional[BaseException],
) -> tuple[bool, Optional[ErrorStrategy]]:
    """Choose reconnect versus stop for one SSE failure.

    A timeout means the chat was quiet, so reconnect. HTTP 204 means Rumble
    has ended the chat, so stop. Other HTTP failures stop as well and are
    raised to the caller; they are not treated as "the stream ended".
    A dropped connection or a clean EOF also reconnects, so the next status
    code is what decides.

    Args:
        error: The failure from `SSEClient`, or None if the server closed the stream.

    Returns:
        The `ErrorStrategy` action (`FAIL` or `CONTINUE`) and None to keep this strategy.
    """

    if isinstance(error, (HTTPStatusError, HTTPContentTypeError)):
        return (ErrorStrategy.FAIL, None)
    # Timeouts, clean EOF (error is None), and other I/O errors.
    return (ErrorStrategy.CONTINUE, None)


class ChatAPI():
    """The Rumble internal chat API

    The live stream is read with `launchdarkly-eventsource`.
    """

    def __init__(
        self,
        stream_id: SupportsInt | str,
        servicephp: Optional[ServicePHP] = None,
        history_len: int = 1000,
        read_timeout: float = static.Delays.sse_read_timeout,
        reconnect_delay: float = static.Delays.sse_reconnect_delay,
        on_ended: Optional[Callable[[], None]] = None,
    ):
        """The Rumble internal chat API

    Args:
        stream_id (int, str): The chat popout id, as a base 10 int or as
            that same number in base 36 with no prefix. Can be obtained from:
                - The RLS API.
                - The chat pop-out window URL: `rumble.com/chat/popup/<id>`.
                - The video embed URL: `rumble.com/embed/v<id>` (be sure to trim off the V).
            WARNING: If a str is passed, this WILL ASSUME BASE 36
            even if only digits are present! Convert to int before passing
            if it is base 10.
        servicephp (ServicePHP): A logged in Service.PHP agent for two-way.
            Defaults to None, view chat as a guest.
        history_len (int): Length of message history to store.
            Defaults to 1000.
        read_timeout (float): Seconds to wait for the next SSE bytes before
            reconnecting. Defaults to 90. Silence is not the end of the chat.
        reconnect_delay (float): Seconds to wait before that reconnect.
            Defaults to 2.
        on_ended (Callable): Optional callback, called once with no
            arguments when the stream stops. That includes HTTP 204, the
            iterator ending, and `close()`. Defaults to None.
            """

        self.stream_id: str = utils.ensure_b36(stream_id)
        """The stream ID in base 36"""

        self.__mailbox = deque()  # A mailbox if you will
        self.__history = []  # Chat history
        self.history_len: int = history_len
        """How many messages to store in history"""

        self.pinned_message: Optional[Message] = None
        """If a message is pinned, it is assigned to this"""

        self.users: dict[int, User] = {}
        """Users by user ID"""

        self.channels: dict[int, Channel] = {}
        """Channels by channel ID"""

        self.badges: dict[str, UserBadge] = {}
        """User badge types by slug"""

        self.read_timeout: float = read_timeout
        """Seconds of SSE silence before reconnecting"""

        self.reconnect_delay: float = reconnect_delay
        """Seconds to wait before reconnecting after a timeout or drop"""

        self.on_ended: Optional[Callable[[], None]] = on_ended
        """Optional callback, called once with no arguments when the stream stops"""

        self._closed = threading.Event()
        """Set when close() has been requested. Safe to check from any thread."""

        self._state_lock = threading.Lock()
        """Guards close bookkeeping. Never held while reading the stream."""

        self._ended_notified = False
        """True after on_ended has been called"""

        self._seen_message_ids: set[int] = set()
        """Message IDs already delivered. Every connection sends the chat history again."""

        self._action_iter: Optional[Iterator] = None
        """The single SSEClient.all iterator. One reader thread only."""

        # Generate our URLs
        self.sse_url: str = static.URI.ChatAPI.sse_stream.format(
            stream_id_b10=self.stream_id_b10)
        """The URL of the chat SSE stream"""

        self.message_api_url = static.URI.ChatAPI.message.format(
            stream_id_b10=self.stream_id_b10)
        """The URL of the chat API"""

        self.client: Optional[SSEClient] = self._make_sse_client()
        """The launchdarkly-eventsource client for the chat SSE stream"""

        #  If we have session login, use it
        self.servicephp: ServicePHP = servicephp
        """The ServicePHP wrapper for two-way chat interaction"""

        self.last_send_time: float = 0
        """The last time we sent a message"""

        # Parse the init data (must do AFTER we have servicephp).
        # HTTP 204 here means the chat was already over.
        try:
            init_json = self.__next_event_json()
            if not init_json:
                raise ChatClosed(f"Chat {self.stream_id} ended before init")
            self.parse_init_data(init_json)
        except ChatClosed:
            raise
        except Exception:
            self._shutdown_socket()
            raise

    def __repr__(self) -> str:
        """String to represent this object"""
        return f"{type(self).__name__}(stream_id={self.stream_id})"

    def _make_sse_client(self) -> SSEClient:
        """Build the SSE client."""

        # close() from another thread calls HTTPResponse.shutdown() (urllib3 >= 2.3).
        if not hasattr(urllib3.response.HTTPResponse, "shutdown"):
            raise RuntimeError(
                "urllib3>=2.3 is required so ChatAPI.close() can unblock a waiting read"
            )
        timeout = urllib3.Timeout(
            connect=static.Delays.sse_connect_timeout,
            read=self.read_timeout,
        )
        return SSEClient(
            connect=ConnectStrategy.http(
                url=self.sse_url,
                urllib3_request_options={"timeout": timeout},
            ),
            initial_retry_delay=self.reconnect_delay,
            # Rumble sends no SSE event ids, so Last-Event-ID cannot resume the stream.
            error_strategy=ErrorStrategy.from_lambda(_rumble_sse_error_action),
        )

    def _shutdown_socket(self):
        """Mark the chat closed and close the SSE client, without on_ended.

        Thread-safe. `SSEClient.close()` wakes a blocked read on Linux.
        """

        with self._state_lock:
            self._closed.set()
            client = self.client
        if client is not None:
            with contextlib.suppress(Exception):
                client.close()

    def _notify_ended(self):
        """Call on_ended once. The callback is not invoked while the lock is held."""

        with self._state_lock:
            if self._ended_notified:
                return
            self._ended_notified = True
            callback = self.on_ended
        if callback is not None:
            callback()

    def close(self):
        """Close the chat connection.

        Thread-safe. Calling this from another thread unblocks `get_message()`
        waiting on the SSE read (promptly on Linux; on Windows the read may
        wait until `read_timeout`). Safe to call more than once. Runs `on_ended`
        the first time.
        """

        self._shutdown_socket()
        self._notify_ended()

    def __enter__(self) -> ChatAPI:
        """Return this chat so it can be used as a context manager."""

        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        """Close the chat stream when leaving the `with` block."""

        self.close()

    @property
    def chat_running(self) -> bool:
        """Status of wether the chat is still open"""

        return not self._closed.is_set()

    @property
    def session(self) -> requests.Session | None:
        """Our requests session, if we have one"""
        if not self.servicephp:
            return None
        return self.servicephp.session

    @property
    def scraper(self) -> Optional[scraping.Scraper]:
        """An HTML scraper for getting data like mute records, if we have a ServicePHP"""
        if not self.servicephp:
            return None
        return self.servicephp.scraper

    @property
    def logged_in(self) -> bool:
        """Are we logged in?"""
        return bool(self.servicephp and self.servicephp.session_token)

    @property
    def history(self) -> tuple[Message, ...]:
        """The chat history, trimmed to history_len"""
        return tuple(self.__history)

    def send_message(self, text: str, channel_id: Optional[SupportsInt] = None) -> (int, User):
        """Send a message in chat (blocking, auto-prevents sending messages faster than Rumble allowd)

    Args:
        text (str): The message text.
        channel_id (int): Numeric ID of the channel to use.
            Defaults to None.

    Returns:
        ID (int): The ID of the sent message.
        User (User): Your current chat user information.
        """

        assert self.logged_in, "Not logged in, cannot send message"
        assert len(text) <= static.Message.max_len, "Mesage is too long"
        curtime = time.monotonic()
        time.sleep(max((  # Make sure we don't try to send messages too fast
            self.last_send_time + static.Message.send_cooldown - curtime,
            0,
            )))
        assert self.servicephp.options_check(
            self.message_api_url, "POST"), "Rumble denied options request to post message"
        r = self.session.post(
            self.message_api_url,
            json={
                "data": {
                    "request_id": utils.generate_request_id(),
                    "message": {
                        "text": text
                    },
                    "rant": None,
                    "channel_id": int(channel_id) if channel_id else None,
                }
            },
            timeout=static.Delays.request_timeout,
        )

        if r.status_code != 200:
            print("Error: Sending message failed,", r, r.text)
            return

        self.last_send_time = time.monotonic()

        return int(r.json()["data"]["id"]), User(r.json()["data"]["user"], self)

    def command(self, command_message: str) -> dict:
        """Send a native chat command

    Args:
        command_message (str): The message you would send to launch this command in chat.

    Returns:
        JSON (dict): The JSON returned by the command.
        """
        assert self.logged_in, "Not logged in, cannot send command"
        assert command_message.startswith(
            static.Message.command_prefix), "Not a command message"
        r = self.session.post(
            static.URI.ChatAPI.command,
            data={
                "video_id": self.stream_id_b10,
                "message": command_message,
            },
            timeout=static.Delays.request_timeout,
        )
        assert r.status_code == 200, f"Command failed: {r}\n{r.text}"
        return r.json()

    def delete_message(self, message: SupportsInt) -> bool:
        """Delete a message in chat.

    Args:
        message (SupportsInt): Object which when converted to integer is the target message ID.

    Returns:
        success (bool): Wether the operation succeeded or not.
            NOTE: Method will also print an error message if it failed.
        """

        assert not hasattr(
            message, "deleted") or not message.deleted, "Message was already deleted"

        assert self.logged_in, "Not logged in, cannot delete message"
        assert self.servicephp.options_check(
            self.message_api_url + f"/{int(message)}", "DELETE"), "Rumble denied options request to delete message"

        r = self.session.delete(
            self.message_api_url + f"/{int(message)}",
            timeout=static.Delays.request_timeout,
        )

        if r.status_code != 200:
            print("Error: Deleting message failed,", r,
                  r.content.decode(static.Misc.text_encoding))
            return False

        if hasattr(message, "deleted"):
            message.deleted = True

        return True

    def pin_message(self, message: SupportsInt):
        """Pin a message

        Args:
            message (SupportsInt): Converting this to int must return a chat message ID.
        """

        assert self.logged_in, "Not logged in, cannot pin message"
        return self.servicephp.chat_pin(self.stream_id_b10, message)

    def unpin_message(self, message: Optional[SupportsInt] = None):
        """Unpin the pinned message

        Args:
            message (SupportsInt): Message to unpin.
                Defaults to None, unpin known pinned message.
        """

        assert self.logged_in, "Not logged in, cannot unpin message"
        if not message:
            message = self.pinned_message
        assert message, "No known pinned message and ID not provided"
        return self.servicephp.chat_pin(self.stream_id_b10, message, unpin=True)

    def mute_user(self, user: str, duration: int = None, total: bool = False):
        """Mute a user.

        Args:
            user (str): Username to mute.
            duration (int): How long to mute the user in seconds.
                Defaults to infinite.
            total (bool): Wether or not they are muted across all videos.
                Defaults to False, just this video.
        """

        assert self.logged_in, "Not logged in, cannot mute user"
        return self.servicephp.mute_user(
            username=str(user),
            is_channel=False,
            video=self.stream_id_b10,
            duration=duration,
            total=total
        )

    def unmute_user(self, user: str):
        """Unmute a user.

        Args:
            user (str): Username to unmute
        """

        assert self.logged_in, "Not logged in, cannot unmute user"

        # If the user object has a username attribute, use that
        #  because most user objects will __str__ into their base 36 ID
        if hasattr(user, "username"):
            user = user.username

        record_id = self.scraper.get_muted_user_record(str(user))
        assert record_id, "User was not in muted records"
        self.servicephp.unmute_user(record_id)

    def __next_event_json(self) -> dict | None:
        """Wait for the next event from the SSE and parse the JSON

        Returns:
            json (dict | None): The next event, or None if the chat has ended.
        """

        if self._closed.is_set():
            print("Chat closed, cannot retrieve new JSON data.")
            return None

        if self._action_iter is None:
            self._action_iter = iter(self.client.all)

        while not self._closed.is_set():
            try:
                action = next(self._action_iter)
            except StopIteration:
                self.close()
                print("Chat has closed.")
                return None
            except HTTPStatusError as exc:
                # 204 is Rumble's "this chat has ended" on connect or reconnect.
                # Any other status is an error, not a quiet or finished chat.
                if exc.status == 204:
                    self.close()
                    print("Chat has closed.")
                    return None
                self._shutdown_socket()
                raise
            except Exception:
                if self._closed.is_set():
                    self.close()
                    print("Chat has closed.")
                    return None
                self._shutdown_socket()
                raise

            if self._closed.is_set():
                self.close()
                print("Chat has closed.")
                return None

            if isinstance(action, Fault):
                # CONTINUE faults are timeouts and dropped connections.
                # The client reconnects; a following 204 is what ends the chat.
                if isinstance(action.error, HTTPStatusError) and action.error.status == 204:
                    self.close()
                    print("Chat has closed.")
                    return None
                if self._closed.is_set():
                    self.close()
                    print("Chat has closed.")
                    return None
                if _is_timeout(action.error):
                    print("Chat stream read timed out; reconnecting.")
                else:
                    print("Chat stream interrupted; reconnecting.")
                continue

            if not isinstance(action, Event):
                # Start (connected) and Comment (Rumble sends ": ") carry no payload.
                continue

            if not action.data:  # Blank SSE event
                print("Blank SSE event:>", action, "<:")
                continue

            return json.loads(action.data)

        self.close()
        print("Chat has closed.")
        return None

    def parse_init_data(self, jsondata: dict):
        """Extract initial chat data from the SSE init event JSON

    Args:
        jsondata (dict): The JSON data returned by the initial SSE connection.
        """

        if jsondata["type"] != "init":
            print(jsondata)
            raise ValueError("That is not init json")

        # Parse pre-connection users, channels, then messages
        self.update_users(jsondata)
        self.update_channels(jsondata)
        self.update_mailbox(jsondata)

        # Load the chat badges
        self.load_badges(jsondata)

        self.rants_enabled = jsondata["data"]["config"]["rants"]["enable"]
        # subscription TODO
        # rant levels TODO
        self.message_length_max = jsondata["data"]["config"]["message_length_max"]

    def update_mailbox(self, jsondata: dict):
        """Parse chat messages from an SSE data JSON

        Every time a chat client connects, Rumble delivers all the messages
        in the chat history. This background reconnection skips message ids
        already seen, so that history is not delivered again.

    Args:
        jsondata (dict): A JSON data block from an SSE event.
        """

        # Skip any id already seen, including messages moved to history or cleared.
        for message_json in jsondata["data"].get("messages", []):
            message_id = int(message_json["id"])
            if message_id in self._seen_message_ids:
                continue
            message = Message(message_json, self)
            self._seen_message_ids.add(message_id)
            self.__mailbox.append(message)

    def clear_mailbox(self):
        """Delete anything in the mailbox

        Message ids that were already seen stay remembered, so a reconnect
        does not deliver that backlog again.
        """

        self.__mailbox.clear()

    def update_users(self, jsondata: dict):
        """Update our dictionary of users from an SSE data JSON

    Args:
        jsondata (dict): A JSON data block from an SSE event.
        """

        for user_json in jsondata["data"].get("users", []):
            try:
                # Update an existing user's JSON
                self.users[int(user_json["id"])]._jsondata = user_json
            except KeyError:  # User is new
                self.users[int(user_json["id"])] = User(user_json, self)

    def update_channels(self, jsondata: dict):
        """Update our dictionary of channels from an SSE data JSON

    Args:
        jsondata (dict): A JSON data block from an SSE event.
        """

        for channel_json in jsondata["data"].get("channels", []):
            try:
                # Update an existing channel's JSON
                self.channels[int(channel_json["id"])]._jsondata = channel_json
            except KeyError:  # Channel is new
                self.channels.update(
                    {int(channel_json["id"]): Channel(channel_json, self)})

    def load_badges(self, jsondata: dict):
        """Create our dictionary of badges from an SSE data JSON

    Args:
        jsondata (dict): A JSON data block from an SSE event.
        """

        self.badges = {badge_slug: UserBadge(
            badge_slug, jsondata["data"]["config"]["badges"][badge_slug], self) for badge_slug in jsondata["data"]["config"]["badges"].keys()}

    @property
    def stream_id_b10(self) -> int:
        """The chat ID in use"""
        return utils.base_36_to_10(self.stream_id)

    def get_message(self) -> Message | None:
        """Return the next chat message (parsing any additional data).

        Waits for it to come in. Rumble does not send an ended SSE event, so a read timeout reconnects and HTTP 204 on that connection means the chat is over and this returns None. Also returns None after `close()`.

        Returns:
            result (Message | None): Either the next chat message or NoneType.
        """

        # We don't already have messages
        while not self.__mailbox:
            jsondata = self.__next_event_json()

            # The chat has closed
            if not jsondata:
                return

            # Messages were deleted
            if jsondata["type"] in ("delete_messages", "delete_non_rant_messages"):
                # Flag the messages in our history as being deleted
                for message in self.__history:
                    if message.message_id in jsondata["data"]["message_ids"]:
                        message.deleted = True

            # Re-initialize (could contain new messages)
            elif jsondata["type"] == "init":
                self.parse_init_data(jsondata)

            # Pinned message
            elif jsondata["type"] == "pin_message":
                self.pinned_message = Message(
                    jsondata["data"]["message"], self)

            # New messages
            elif jsondata["type"] == "messages":
                # Parse users, channels, then messages
                self.update_users(jsondata)
                self.update_channels(jsondata)
                self.update_mailbox(jsondata)

            # Unimplemented event type
            else:
                print("API sent an unimplemented SSE event type")
                print(jsondata)

        m = self.__mailbox.popleft()  # Get the oldest message in the mailbox
        self.__history.append(m)  # Add the message to the history

        # Make sure the history is not too long, clipping off the oldest messages
        del self.__history[: max((len(self.__history) - self.history_len, 0))]

        # Return the next message from the mailbox
        return m
