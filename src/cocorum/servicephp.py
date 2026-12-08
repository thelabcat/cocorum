#!/usr/bin/env python3
"""Service.PHP interactions

Control Rumble via Service.PHP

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

from typing import Optional, SupportsInt
import requests
import ssl
import bs4
from . import scraping
from . import static
from . import utils
from .basehandles import *
from .jsonhandles import JSONObj


class APIUserBadge(JSONObj, BaseUserBadge):
    """A badge of a user as returned by the API"""

    def __init__(self, slug: str, jsondata: dict):
        """A badge of a user as returned by the API.

        Args:
            slug (str): The string identifier of the badge.
            jsondata (dict): The JSON data block of the badge.
        """

        JSONObj.__init__(self, jsondata)
        self.slug: str = slug
        """The unique identification for this badge type"""

        self.__icon = None

    @property
    def label(self) -> str:
        """A dictionary of lang:label pairs"""
        return self["label"]

    @property
    def icon_url(self) -> str:
        """The URL of the badge's icon"""
        return static.URI.rumble_base + self["icons"][static.Misc.badge_icon_size]


class APIComment(JSONObj, BaseComment):
    """A comment on a video as returned by a successful attempt to make it"""

    def __init__(self, jsondata: dict, servicephp: ServicePHP):
        """A comment on a video as returned by a successful attempt to make it

        Args:
            jsondata (dict): The JSON block for a single comment.
            servicephp (ServicePHP): The ServicePHP object that spawned us.
        """

        JSONObj.__init__(self, jsondata)
        self.servicephp: ServicePHP = servicephp
        """Our parent ServicePHP wrapper"""

        # Badges of the user who commented if we have them
        if self.get("comment_user_badges"):
            self.user_badges = {
                slug: APIUserBadge(slug, data)
                for slug, data in self["comment_user_badges"].items()
            }

    def __repr__(self) -> str:
        """String to represent this object"""
        return f"{type(self).__name__}(user_display='{self.user_display}', text=\"{self.text}\")"

    @property
    def comment_id(self) -> int:
        """The numeric ID of the comment in base 10"""
        return int(self["comment_id"])

    @property
    def text(self) -> str:
        """The text of the comment"""
        return self["comment_text"]

    @property
    def user_display(self) -> str:
        """The display name of the user who commented"""
        return self["comment_user_display"]

    @property
    def tree_size(self):
        """TODO"""
        return self["comment_tree_size"]


class APIUser(JSONObj, BaseUser):
    """User data as returned by the API"""

    def __init__(self, jsondata: dict, servicephp: ServicePHP):
        """User data as returned by the API.

        Args:
            jsondata (dict): The JSON data block of a single user.
            servicephp (ServicePHP): The ServicePHP object that spawned us.
        """

        JSONObj.__init__(self, jsondata)
        self.servicephp: ServicePHP = servicephp
        """Our parent ServicePHP wrapper"""

        # Our profile picture data
        self.__picture = None

    def __repr__(self) -> str:
        """String to represent this object"""
        return (
            f"{type(self).__name__}(username='{self.username}', user_id={self.user_id})"
        )

    @property
    def user_id(self) -> int:
        """The numeric ID of the user in base 10"""
        return self["id"]

    @property
    def user_id_b10(self) -> int:
        """The numeric ID of the user in base 10"""
        return self.user_id

    @property
    def user_id_b36(self) -> str:
        """The numeric ID of the user in base 36"""
        return utils.base_10_to_36(self.user_id)

    @property
    def username(self) -> str:
        """The username of the user"""
        return self["username"]

    @property
    def picture_url(self) -> str:
        """The URL of the user's profile picture"""
        return self["picture"]

    @property
    def picture(self) -> bytes:
        """The user's profile picture as a bytes string"""
        if not self.picture_url:  # The profile picture is blank
            return b""

        if not self.__picture:  # We never queried the profile pic before
            response = requests.get(
                self.picture_url, timeout=static.Delays.request_timeout
            )
            assert response.status_code == 200, f"Status code {response.status_code}"

            self.__picture = response.content

        return self.__picture

    @property
    def verified_badge(self):
        """Is the user verified?"""
        # TODO Unknown return type
        return self["verified_badge"]

    @property
    def followers(self) -> int:
        """The number of followers this user has"""
        return self["followers"]

    @property
    def followed(self) -> bool:
        """TODO -> Bool"""
        return self["followed"]


class APIPlaylist(JSONObj, BasePlaylist):
    """Playlist as returned by the API"""

    def __init__(self, jsondata: dict, servicephp: ServicePHP):
        """Playlist as returned by the API.

        Args:
            jsondata (dict): The JSON data block of a playlist.
            servicephp (ServicePHP): The ServicePHP object that spawned us.
        """

        JSONObj.__init__(self, jsondata)
        self.servicephp: ServicePHP = servicephp
        """Our parent ServicePHP wrapper"""

        self.user: APIUser = APIUser(jsondata["user"], self.servicephp)
        """The user that created this playlist"""

    @property
    def playlist_id(self) -> str:
        """The numeric playlist ID in base 64"""
        return self["id"]

    @property
    def title(self) -> str:
        """The title of the playlist"""
        return self["title"]

    @property
    def description(self) -> str:
        """The description of the playlist"""
        return self["description"]

    @property
    def visibility(self) -> str:
        """The visibility of the playlist"""
        return self["visibility"]

    @property
    def url(self) -> str:
        """The URL of the playlist"""
        return self["url"]

    @property
    def channel(self):
        """The channel the playlist is under, can be None"""
        # TODO Unknown return type
        return self["channel"]

    @property
    def created_on(self) -> float:
        """The time the playlist was created in seconds since epoch"""
        return utils.parse_timestamp(self["created_on"])

    @property
    def updated_on(self) -> float:
        """The time the playlist was last updated in seconds since epoch"""
        return utils.parse_timestamp(self["updated_on"])

    @property
    def permissions(self):
        """The permissions the ServicePHP user has on this playlist"""
        # TODO Unknown return type
        return self["permissions"]

    @property
    def num_items(self) -> int:
        """The number of items in the playlist"""
        return self["num_items"]

    @property
    def is_following(self) -> bool:
        """TODO -> Bool"""
        return self["is_following"]

    @property
    def items(self):
        """The items of the playlist"""
        # TODO unwrapped JSON data I think
        return self["items"]

    @property
    def extra(self):
        """TODO -> None, unknown"""
        return self["extra"]


class TwoFacAuth(JSONObj):
    """Handle and use the resposne data from the 2FA request"""

    def __init__(self, jsondata: dict, servicephp: ServicePHP):
        """Handle and use the resposne data from the 2FA request.

        Args:
            jsondata (dict): The JSON data block of the 2FA first step data.
            servicephp (ServicePHP): The ServicePHP object that spawned us.
        """

        JSONObj.__init__(self, jsondata)
        self.servicephp: ServicePHP = servicephp
        """Our parent ServicePHP wrapper"""

    def __repr__(self) -> str:
        """String to represent this object"""
        return f"{type(self).__name__}(<{self.servicephp.username}>)"

    @property
    def totp_id(self) -> str | None:
        """Is None when 2FA is disabled"""
        return self["totp_id"]

    @property
    def user_key(self) -> str | None:
        """Is None when 2FA is disabled"""
        return self.get("user_key")

    @property
    def options(self) -> tuple:
        """The options we have for 2FA"""
        # 2FA is disabled it totp_id is None, so we have no options
        if not self.totp_id:
            return tuple()

        return tuple(
            option for option, available in self["options"].items() if available
        )

    def request_2fa_code(self, option: str = "authenticator") -> str | None:
        """Tell Rumble to send the user a 2FA code

        Args:
            option (str): The 2FA option to use. Must be in self.options.
                Defaults to "authenticator" app.

        Returns:
            sent_to (str | None): The code destination, semi-censored.
                If 'authenticator' was used, returns None, as such apps
                generate the 2FA codes on demand."""

        assert self.options, "2FA is not enabled on this account"

        assert (
            option in self.options
        ), f"Option '{option}' is not enabled on this account for 2FA"

        if option == "email":
            r = self.servicephp.sphp_request(
                "user.2fa.request_email_code",
                data={
                    "totp_id": self.totp_id,
                    "user_key": self.user_key,
                },
                logged_in=False,
            )
            return r.json()["data"]["sent_to"]

        if option == "phone":
            r = self.servicephp.sphp_request(
                "user.2fa.request_sms_code",
                data={
                    "totp_id": self.totp_id,
                    "user_key": self.user_key,
                },
                logged_in=False,
            )
            return r.json()["data"]["sent_to"]

        if option == "authenticator":
            # Nothing for us to do
            return None

        raise NotImplementedError(
            f"Cocorum does not support option '{option}' for 2FA."
        )


class SSLContextAdapter(requests.adapters.HTTPAdapter):
    """Use Python's default TLS settings; Rumble/Cloudflare rejects urllib3's"""

    def init_poolmanager(self, *args, **kwargs):
        kwargs["ssl_context"] = ssl.create_default_context()
        return super().init_poolmanager(*args, **kwargs)


class ServicePHP:
    """Interact with Rumble's service.php API"""

    def __init__(self, username: str = None, token: str | dict = None):
        """Interact with Rumble's service.php API.

        Args:
            username (str): The username we will be working under.
                Defaults to None, refer to token.
            token (str | dict): A pre-existing session token.
                Defaults to None, await login.
        """

        assert username or token, "Must pass at least one thing to log in with"

        # Set up initial auth data variables
        self.username: str | None = username
        """The username this ServicePHP wrapper is working under"""

        self.session = requests.Session()
        """requests.Session for persistent cookies and TLS context"""

        self.session.headers.update(static.RequestHeaders.user_agent)

        # Must be after session
        self.session_token = token

        # Need to set the TLS settings to something CloudFlare likes
        self.session.mount("https://", SSLContextAdapter(max_retries=3))

        # Stored ID of the logged in user
        self.__user_id = None

        self._scraper = None
        """Our Scraper, created the first time .scraper is accessed"""

    def __repr__(self) -> str:
        """String to represent this object"""
        return f"{type(self).__name__}(username={self.username}, <{'not ' * bool(self.session_token)}logged in>)"

    @property
    def scraper(self) -> scraping.Scraper:
        """An HTML scraper that shares this ServicePHP session"""
        if self._scraper is None:
            self._scraper = scraping.Scraper(self)
        return self._scraper

    @property
    def session_token(self) -> str:
        """The token stored in our session cookie, empty if if we are not logged in"""
        return self.session.cookies.get(static.Misc.session_token_key)

    @session_token.setter
    def session_token(self, token: str | dict | None):
        """Set our session token (does not logout if set to None)"""
        # Token is a cookie dict, extract to token string
        if isinstance(token, dict):
            token = token[static.Misc.session_token_key]

        # Enforce that token is now a string or nothing
        assert isinstance(token, str) or not token, f"Token must be a str, cookie dict, or test false, got {type(token)}"

        self.session.cookies.set(static.Misc.session_token_key, token)

        # If the token is something, ensure it works
        if token:
            assert self.test_session(), "Token is invalid"

    @property
    def user_id(self) -> int:
        """The numeric ID of the logged in user in base 10"""
        # We do not have a user ID, extract it from the unread notifications response
        if self.__user_id is None:
            j = self.sphp_request(
                "user.has_unread_notifications",
                method="GET",
            ).json()
            # The API suffixes the base 36 user ID with _u for some reason
            self.__user_id = utils.base_36_to_10(
                j["user"]["id"].removeprefix("_u"))

        return self.__user_id

    @property
    def user_id_b10(self) -> int:
        """The numeric ID of the logged in user in base 10"""
        return self.user_id

    @property
    def user_id_b36(self) -> str:
        """The numeric ID of the logged in user in base 36"""
        return utils.base_10_to_36(self.user_id)

    def test_session(self):
        """Determine if our current session token is valid"""
        if not self.session_token:
            return False

        r = self.session.get(
            static.URI.login_test,
            timeout=static.Delays.request_timeout,
        )

        # If this code is 200, we still need to log in and it FAILED
        return r.status_code == 409

    def sphp_request(
        self,
        service_name: str,
        data: dict = {},
        additional_params: dict = {},
        method: str = "POST",
    ) -> requests.Response:
        """
        Make a request to Service.PHP with common settings

        Args:
            service_name (str): The name parameter of the specific PHP service
            data (dict): Form data.
                Defaults to {}.
            additional_params (dict): Any additional query string parameters.
                Defaults to {}.
            method (str): What request method to use.
                Defaults to 'POST'.

        Returns:
            response (requests.Response): The response from Rumble.
        """

        params = {"name": service_name}
        params.update(additional_params)
        r = self.session.request(
            method,
            static.URI.servicephp,
            params=params,
            data=data,
            timeout=static.Delays.request_timeout,
        )
        assert (
            r.status_code == 200
        ), f"Service.PHP request for {service_name} failed: {r}\n{r.text}"
        # If the request json has a data -> success value, make sure it is True
        d = r.json().get("data")
        if isinstance(d, dict):
            assert d.get(
                "success", True
            ), f"Service.PHP request for {service_name} failed: \n{r.text}"
        # Data was not a dict but was not empty
        elif d:
            print(
                f"Service.PHP request for {service_name} did not fail but returned unknown data type {type(d)}: {d}"
            )

        return r

    def options_check(self, url: str, method: str, origin=static.URI.rumble_base, cookies: dict = {}, params: dict = {}) -> bool:
        """Check of we are allowed to do method on url via an options request

        Args:
            url (str): The URL to check at.
            method (str): The HTTP method to check permission for.
            origin (str): The origin header of the options request.
                Defaults to static.URI.rumble_base
            cookies (dict): Cookie dict to use in the request.
                Defaults to no cookies.
            params (dict): Parameters to use in the request.
                Defaults to no parameters.

        Returns:
            Result (bool): Is the HTTP method allowed at the URL?
        """

        r = self.session.options(
            url,
            headers={
                'Access-Control-Request-Method': method.upper(),
                'Access-Control-Request-Headers': 'content-type',
                'Origin': origin,
            },
            cookies=cookies,
            params=params,
            timeout=static.Delays.request_timeout,
        )
        return r.status_code == 200

    def get_hashed_password(self, password: str) -> str:
        """Use Rumble's salts to hash a pasword for login

        Args:
            password (str): The password to hash with the salts.

        Returns:
            hashed (str): The hashed password to use in the rest of the login.
        """

        # Get salts
        r = self.sphp_request(
            "user.get_salts",
            data={"username": self.username},
            additional_params={"response_type": "session"},
        )
        salts = r.json()["data"]["salts"]

        return ",".join(utils.calc_password_hashes(password, salts))

    def get_2fa_first_step(self, password_hashes: str) -> TwoFacAuth:
        """Get 2FA info on our account as a first 2FA step

        Args:
            password_hashes (str): The hashed password.

        Returns:
            info (TwoFacAuth): Information on 2FA."""

        r = self.sphp_request(
            "user.2fa.first_step",
            data={
                "legacy_password": 1,  # TODO
                "login": self.username,
                "password": password_hashes,
                "redirect_uri": static.URI.rumble_base,
            },
        )

        return TwoFacAuth(r.json()["data"], self)

    def login_basic(self, password: str) -> TwoFacAuth | None:
        """Perform a basic password authentication as the first step of login.
            If successful, sets our session token and returns None.
            If incomplete, returns TwoFacAuth() for next step.

        Args:
            password (str): The password to login with.

        Returns:
            result (TwoFacAuth | None): The result of the first login step.
                None means login is complete.
        """

        # Get the password hash to start off
        ph = self.get_hashed_password(password)

        # Check for 2FA
        two_fac_info = self.get_2fa_first_step(ph)

        # 2FA is enabled
        if two_fac_info.totp_id:  # two_fac_auth.options:
            return two_fac_info

        # Get session token for non-2FA
        r = self.sphp_request(
            "user.login",
            data={
                "username": self.username,
                # Hash the password using the salts
                "password_hashes": ph,
            },
        )

        j = r.json()
        assert j["data"]["session"], f"Login failed: No token returned\n{r.json()}"
        # Cookie is auto-saved to session

        return None

    def login_second_factor(self, two_fac_auth: TwoFacAuth, code: str):
        """Complete login with a 2FA code.

        Args:
            two_fac_auth (TwoFacAuth): 2FA information on this account.
            code (str): The code to enter."""

        # If this fails, sphp_request will raise AssertionError
        r = self.sphp_request(
            "user.2fa.verify_totp",
            data={
                "code": code,
                "redirect_url": static.URI.rumble_base,
                "totp_id": two_fac_auth.totp_id,
                "user_key": two_fac_auth.user_key,
            },
        )

        assert self.test_session(), f"Second factor failed, did not save cookie\n{r.json()}"

    def logout(self):
        """Log out this ServicePHP instance"""
        self.sphp_request("user.logout", method="GET")
        # Note: token cookie auto-clears from session on logout

    def chat_pin(
        self, stream_id: SupportsInt | str, message: SupportsInt, unpin: bool = False
    ):
        """Pin or unpin a message in a chat.

        Args:
            stream_id (int | str): ID of the stream in base 10 or 36.
            message (int): Converting this to int must return a chat message ID.
            unpin (bool): If true, unpins a message instead of pinning it.
        """

        self.sphp_request(
            f"chat.message.{"un" * unpin}pin",
            data={
                "video_id": utils.ensure_b10(stream_id),
                "message_id": int(message),
            },
        )

    def mute_user(
        self,
        username: str,
        is_channel: bool = False,
        video: Optional[SupportsInt] = None,
        duration: Optional[int] = None,
        total: bool = False,
    ):
        """Mute a user or channel by name.

        Args:
            username (str): The user to mute.
            is_channel (bool): Is this a channel name rather than a username?
            video (SupportsInt): The video to mute the user on.
                Defaults to None.
            duration (int): How long the user will be muted for, in seconds.
                Defaults to None, mute permanently.
            total (bool): Is this a mute across all videos?
                Defaults to False, requires video if False.

        Raises:
            ValueError: total is False and no video was given.
        """

        if not total and video is None:
            raise ValueError("A video is required to mute on a single video")

        self.sphp_request(
            "moderation.mute",
            data={
                "user_to_mute": username,
                "entity_type": ("user", "channel")[is_channel],
                "video": int(video) if video else None,
                "duration": duration,
                "type": ("video", "total")[total],
            },
        )

    def unmute_user(self, record_id: SupportsInt):
        """Unmute a user.

        Args:
            record_id: The numeric ID of the mute record to undo.
        """

        self.sphp_request(
            "moderation.unmute",
            data={
                "record_id": int(record_id),
            },
        )

    def _is_comment_elem(self, e: bs4.Tag) -> bool:
        """Check if a beautifulsoup element is a comment.

        Args:
            e (bs4.Tag): The BeautifulSoup element to test.

        Returns:
            Result (bool): Did the element fit the criteria for being a comment?
        """

        return (
            e.name == "li"
            and "comment-item" in e.get("class")
            and "comments-create" not in e.get("class")
        )

    def comment_list(self, video_id: str | SupportsInt) -> list[scraping.HTMLComment]:
        """Get the list of comments under a video.

        Args:
            video_id (str | SupportsInt): The numeric ID of a video in base 10 or 36.

        Returns:
            Comments (list[scraping.HTMLComment]): A list of scraping.HTMLComment objects.
        """

        r = self.sphp_request(
            "comment.list",
            additional_params={
                "video": utils.ensure_b36(video_id),
            },
            method="GET",
        )
        soup = bs4.BeautifulSoup(r.json()["html"], features="html.parser")
        comment_elems = soup.find_all(self._is_comment_elem)
        return [scraping.HTMLComment(e, self) for e in comment_elems]

    def comment_add(
        self, video_id: SupportsInt | str, comment: str, reply_id: SupportsInt = 0
    ) -> APIComment:
        """Post a comment on a video.

        Args:
            video_id (SupportsInt | str): The numeric ID of a video / stream in base 10 or 36.
            comment (str): What to say.
            reply_id (SupportsInt): The ID of the comment to reply to.
                Defaults to zero (don't reply to anybody).

        Returns:
            Comment (APIComment): The comment, as parsed from the response data.
        """

        r = self.sphp_request(
            "comment.add",
            data={
                "video": utils.ensure_b10(video_id),
                "reply_id": int(reply_id),
                "comment": str(comment),
                "target": "comment-create-1",
            },
        )
        return APIComment(r.json()["data"], self)

    def comment_pin(self, comment_id: SupportsInt, unpin: bool = False):
        """Pin or unpin a comment by ID.

        Args:
            comment_id (SupportsInt): The numeric ID of the comment to pin/unpin.
            unpin (bool): If true, unpins instead of pinning comment.
        """

        self.sphp_request(
            f"comment.{"un" * unpin}pin",
            data={"comment_id": int(comment_id)},
        )

    def comment_delete(self, comment_id: SupportsInt):
        """Delete a comment by ID.

        Args:
            comment_id (SupportsInt): The numeric ID of the comment to delete.
        """

        self.sphp_request(
            "comment.delete",
            data={"comment_id": int(comment_id)},
        )

    def comment_restore(self, comment_id: SupportsInt) -> APIComment:
        """Restore a deleted comment by ID.

        Args:
            comment_id (SupportsInt): The numeric ID of the comment to restore.

        Returns:
            comment (APIComment): The restored comment.
        """

        r = self.sphp_request(
            "comment.restore",
            data={"comment_id": int(comment_id)},
        )
        return APIComment(r.json()["data"], self)

    def get_video_url(self, video_id: SupportsInt | str) -> str:
        """Get the URL of a Rumble video.

        Args:
            video_id (SupportsInt | str): The numeric ID of the video.

        Returns:
            URL (str): The URL of the video.
        """

        r = self.sphp_request(
            "media.share",
            additional_params={
                "video": utils.ensure_b36(video_id),
                "start": 0,
            },
            method="GET",
        )
        soup = bs4.BeautifulSoup(r.json()["html"], features="html.parser")
        elem = soup.find("div", attrs={"class": "fb-share-button share-fb"})
        return elem.attrs["data-url"]

    def playlist_add_video(self, playlist_id: str, video_id: SupportsInt | str):
        """Add a video to a playlist.

        Args:
            playlist_id (str): The numeric ID of the playlist in base 64.
            video_id (SupportsInt | str): The numeric ID of the video to add, in base 10 or 36.
        """

        self.sphp_request(
            "playlist.add_video",
            data={
                "playlist_id": str(playlist_id),
                "video_id": utils.ensure_b10(video_id),
            },
        )

    def playlist_delete_video(self, playlist_id: str, video_id: SupportsInt | str):
        """Remove a video from a playlist.

        Args:
            playlist_id (str): The numeric ID of the playlist in base 64.
            video_id (int, str): The numeric ID of the video to remove, in base 10 or 36.
        """

        self.sphp_request(
            "playlist.delete_video",
            data={
                "playlist_id": str(playlist_id),
                "video_id": utils.ensure_b10(video_id),
            },
        )

    def playlist_add(
        self,
        title: str,
        description: str = "",
        visibility: str = "public",
        channel_id: SupportsInt | str = None,
    ) -> APIPlaylist:
        """Create a new playlist.

        Args:
            title (str): The title of the playlist.
            description (str): Describe the playlist.
                Defaults to nothing.
            visibility (str): Set to public, unlisted, or private via string.
                Defaults to 'public'.
            channel_id (SupportsInt | str): The numeric ID of the channel to create the playlist under.
                Defaults to none.

        Returns:
            Playlist (APIPlaylist): The playlist as parsed from the response data.
        """

        r = self.sphp_request(
            "playlist.add",
            data={
                "title": str(title),
                "description": str(description),
                "visibility": str(visibility),
                "channel_id": str(utils.ensure_b10(channel_id)) if channel_id else None,
            },
        )
        return APIPlaylist(r.json()["data"], self)

    def playlist_edit(
        self,
        playlist_id: str,
        title: str,
        description: str = "",
        visibility: str = "public",
        channel_id: Optional[SupportsInt | str] = None,
    ) -> APIPlaylist:
        """Edit the details of an existing playlist

        Args:
            playlist_id (str): The numeric ID of the playlist to edit in base 64.
            title (str): The title of the playlist.
            description (str): Describe the playlist.
                Defaults to nothing.
            visibility (str): Set to public, unlisted, or private via string.
                Defaults to 'public'.
            channel_id (SupportsInt | str): The numeric ID of the channel to have the playlist under.
                Defaults to None.

        Returns:
            Playlist (APIPlaylist): The playlist as parsed from the response data.
        """

        r = self.sphp_request(
            "playlist.edit",
            data={
                "title": str(title),
                "description": str(description),
                "visibility": str(visibility),
                "channel_id": str(utils.ensure_b10(channel_id)) if channel_id else None,
                "playlist_id": str(playlist_id),
            },
        )
        return APIPlaylist(r.json()["data"], self)

    def playlist_delete(self, playlist_id: str):
        """Delete a playlist.

        Args:
            playlist_id (str): The numeric ID of the playlist to delete in base 64.
        """

        self.sphp_request(
            "playlist.delete",
            data={"playlist_id": str(playlist_id)},
        )

    def raid_confirm(self, stream_id: SupportsInt | str):
        """Confirm a raid, previously set up by command.

        Args:
            stream_id (SupportsInt | str): The numeric ID of the stream to confirm the raid from, in base 10 or 36.
        """

        self.sphp_request(
            "raid.confirm",
            data={"video_id": utils.ensure_b10(stream_id)},
        )

    def reset_rls_api_key(self, channel_id: SupportsInt | str = None) -> bool:
        """
        Reset the Live Stream API URL for a user or channel.

        Args:
            channel_id (SupportsInt | str): The channel to reset the API key for.
                Defaults to None, reset the user API key.

        Returns:
            success (bool): The success attribute of the returned JSON.
        """

        return self.sphp_request(
            "livestream_api.reset_api_key",
            data={
                "channel_id": str(utils.ensure_b10(channel_id)) if channel_id else None
            },
        ).json().get("data", {}).get("success", False)
