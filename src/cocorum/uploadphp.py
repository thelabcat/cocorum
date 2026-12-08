"""
UploadPHP

Interact with Rumble's Upload.PHP API to upload videos.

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

import mimetypes
import random
import re
import time
from pathlib import Path
from typing import Optional, TYPE_CHECKING
from urllib3 import Timeout
import requests
from . import scraping
from . import static
from . import utils
if TYPE_CHECKING:
    from .servicephp import ServicePHP


class UploadResponse:
    """Response to a successful video upload"""

    def __init__(self, jsdata: str):
        """Response to a successful video upload

        Args:
            jsdata (str): The raw JS parameters for upload success
        """
        self._jsdata = jsdata

    def __repr__(self) -> str:
        """String to represent this object"""
        return f"{type(self).__name__}(fid={self.fid}, title=\"{self.title}\")"

    @property
    def jsdata(self) -> str:
        """The raw JS parameters for upload success"""
        return self._jsdata

    def get_str(self, key: str) -> str:
        """Match key:"value" — non-greedy, stops at the closing unescaped quote"""
        pattern = rf'{key}:"((?:\\.|[^"\\])*)"'
        m = re.search(pattern, self._jsdata)
        if not m:
            raise KeyError(f"Missing string field: {key}")
        # Unescape common JS string escapes
        return m.group(1).encode().decode('unicode_escape')

    def get_int(self, key: str) -> int:
        """Match key:int"""
        m = re.search(rf'{key}:(\d+)', self._jsdata)
        if not m:
            raise KeyError(f"Missing int field: {key}")
        return int(m.group(1))

    @property
    def url(self) -> str:
        """The video viewing URL"""
        return self.get_str("url")

    @property
    def fid(self) -> int:
        """The numeric ID of the uploaded video in base 10"""
        return self.get_int("fid")

    @property
    def fid_b10(self) -> int:
        """The numeric ID of the uploaded video in base 10"""
        return self.fid

    @property
    def fid_b36(self) -> str:
        """The numeric ID of the uploaded video in base 36"""
        return utils.base_10_to_36(self.fid)

    @property
    def title(self) -> str:
        """The title of the video"""
        return self.get_str("title")

    @property
    def embed(self) -> str:
        """HTML to use for embedding the video"""
        return self.get_str("embed")

    @property
    def embed_monetize(self) -> str:
        """HTML to use for embedding the video with monetization"""
        return self.get_str("embedMonetize")


class UploadPHP:
    """Upload videos to Rumble"""

    def __repr__(self) -> str:
        """String to represent this object"""
        return f"{type(self).__name__}(<{self.servicephp.username}>)"

    @property
    def scraper(self) -> scraping.Scraper:
        """A scraper to get miscellaneous data we need"""
        return self.servicephp.scraper

    def __init__(self, servicephp: ServicePHP):
        """Upload videos to Rumble.

        Args:
            servicephp (ServicePHP): ServicePHP object, for authentication.
        """

        self.servicephp: ServicePHP = servicephp
        """A ServicePHP instance to authenticate with"""

        self.channels: list[scraping.HTMLChannel] = self.scraper.get_channels()
        """List of channels we can optionally use for upload"""

        self.categories1, self.categories2 = self.scraper.get_categories()
        """Primary and secondary video categories AKA site and media channels"""

        self.__cur_file_size = None
        self.__cur_upload_id = None
        self.__cur_num_chunks = None

    @property
    def session(self):
        """Our logged in session"""
        return self.servicephp.session

    def uphp_request(self, additional_params: dict, method: str = "PUT", data: Optional[dict] = None, timeout: int | float | Timeout = static.Delays.request_timeout) -> requests.Response:
        """Make a request to Upload.PHP with common settings.

        Args:
            additional_params (dict): Query string parameters to add to the base ones
            method (str): What HTTP method to use for the request.
                Defaults to PUT.
            data (dict): Form data for the request.
                Defaults to None.
            timeout (int | float | Timeout): Request timeout.
                Defaults to static.Delays.request_timeout

        Returns:
            Response (requests.Response): The response from the request.
        """

        params = {"api": static.Upload.api_ver}
        params.update(additional_params)
        r = self.session.request(
            method,
            static.URI.uploadphp,
            params=params,
            data=data,
            timeout=timeout,
        )
        assert r.status_code == 200, f"Upload.PHP request failed: {r}\n{r.text}"

        return r

    def ensure_valid_channel_id(self, channel_id) -> int | None:
        """Ensure a channel ID is numeric and a valid channel, or None

    Args:
        channel_id (int | None): The numeric ID of the channel.

    Returns:
        Result (int | None): Either the confirmed channel ID, or None if it didn't exist / wasn't specified.
        """

        # No channel selected
        if not channel_id:
            return None

        # Look for a channel match
        for c in self.channels:
            if c == channel_id:
                return c.channel_id_b10

        print(f"ERROR: No channel match for {channel_id}, defaulting to None")
        return None

    def _chunked_vidfile_upload(self, file_path: str) -> str:
        """Upload a video file to Rumble in chunks

        Args:
            file_path (str): A valid, complete path to the video file for upload.

        Returns:
            Filename (str): The filename of the merged video on the server after upload.
        """

        print("Uploading video in", self.__cur_num_chunks, "chunks")

        # Base upload params
        upload_params = {
            "chunkSz": static.Upload.chunksz,
            "chunkQty": self.__cur_num_chunks,
        }

        with open(file_path, "rb") as f:
            for i in range(self.__cur_num_chunks):
                print(f"Uploading chunk {i + 1}/{self.__cur_num_chunks}")
                # Parameters for this chunk upload
                chunk_params = upload_params.copy()
                chunk_params.update({
                    "chunk": f"{i}_{self.__cur_upload_id}.mp4",
                })

                # Get permission to upload the chunk
                assert self.servicephp.options_check(
                    static.URI.uploadphp,
                    "PUT",
                    params=chunk_params,
                ), f"Chunk {i} upload failed at OPTIONS request."
                # Upload the chunk
                self.uphp_request(chunk_params, data=f.read(
                    static.Upload.chunksz), timeout=static.Delays.upload_request_timeout)

        # Params for the merge request
        merge_params = upload_params.copy()
        merge_params.update({
            "merge": i,
            "chunk": f"{self.__cur_upload_id}.mp4",
        })

        # Tell the server to merge the chunks
        print("Merging chunks at server")
        r = self.uphp_request(merge_params)
        merged_video_fn = r.text
        print("Merged to", merged_video_fn)
        return merged_video_fn

    def _unchunked_vidfile_upload(self, file_path: str) -> str:
        """Upload a video file to Rumble all at once
        WARNING: This does not currently work. Use _chunked_vidfile_upload() instead.

    Args:
        file_path (str): A valid, complete path to the video file for upload.

    Returns:
        Filename (str): The filename of the video on the server after upload.
        """
        NotImplemented
        print("Uploading video")

        with open(file_path, "rb") as f:
            # Get permission to upload the file
            assert self.servicephp.options_check(
                static.URI.uploadphp,
                "POST",
                params={"api": static.Upload.api_ver},
            ), "File upload failed at OPTIONS request."
            # Upload the file
            r = self.uphp_request(
                {}, data=f.read(), timeout=static.Delays.upload_request_timeout, method="POST")

        uploaded_fn = r.text

        # TODO issue #24
        assert len(uploaded_fn) < 100, "Uploaded filename too long to be correct"

        print("Video file on server is", uploaded_fn)
        return uploaded_fn

    def _upload_cthumb(self, file_path: str) -> str:
        """Upload a custom thumbnail for a video

        Args:
            file_path (str): A valid, complete path to the image file for upload.

        Returns:
            Filename (str): Filename of the image on the server after upload.
        """

        ext = file_path.split(".")[-1]
        ct_server_filename = f"ct-{self.__cur_upload_id}.{ext}"
        with open(file_path, "rb") as f:
            assert self.uphp_request(
                {"cthumb": ct_server_filename},
                data={"customThumb": f.read()},
            ).text.strip() == ct_server_filename, "Unexpected thumbnail upload response"

        return ct_server_filename

    def upload_video(self, file_path: str, title: str, category1, **kwargs) -> UploadResponse:
        """Upload a video to Rumble

        Args:
            file_path (str): A valid, complete path to a video file.
            title (str): The video title.
            category1 (int, str): The primary category to upload to, by name or numeric ID.

        Keyword Args:
            description (str): Describe the video.
                Defaults to empty.
            info_who (str): Additional people appearing in the video.
                Defaults to empty.
            info_when (str): When this video was recorded.
                Defaults to unspecified.
            info_where (str): Where this video was recorded.
                Defaults to unspecified.
            info_ext_user (str): Your username on other platforms.
                Defaults to unspecified.
            tags (str): Comma-separated tagging for the video's topics.
                Defaults to empty.
            category2 (int | str): The secondary category to upload to, by name or numeric ID.
                Defaults to empty
            channel_id (int | str): Numeric ID or name of the channel to upload to.
                Defaults to user page upload.
            visibility (str): Visibility of the video, either 'public', 'unlisted', or 'private'.
                Defaults to 'public'.
            availability (str): TODO
                Defaults to free.
            scheduled_publish (int | float): When to publish the video to public later, in seconds since epoch.
                Defaults to publish immediately.
            thumbnail (int | str): Thumbnail to use. Index 0-2 for an auto thumbnail, or a complete, valid local file path for custom.
                Defaults to 0, first auto thumbnail.

        Returns:
            Response (UploadResponse): Data about the upload, parsed from the response.
        """

        video_path = Path(file_path)
        # pathlib treats "" as "."; a blank path is not a file.
        assert file_path and video_path.exists(), "Video file does not exist on disk"

        self.__cur_file_size = video_path.stat().st_size

        assert self.__cur_file_size < static.Upload.max_filesize, "File is too big"

        start_time = int(time.time() * 1000)

        # IDK if the second half of this is correct, TODO
        self.__cur_upload_id = f"{start_time}-{random.randrange(1000000):06}"

        # Is the file large enough that it needs to be chunked
        # TODO: This is a very dumb fix for issue #24
        if True:  # self.__cur_file_size > static.Upload.chunksz:
            # Number of chunks we will need to do, rounded up
            self.__cur_num_chunks = self.__cur_file_size // static.Upload.chunksz + 1
            server_filename = self._chunked_vidfile_upload(file_path)
        else:
            server_filename = self._unchunked_vidfile_upload(file_path)

        end_time = int(time.time() * 1000)

        # Get the uploaded duration
        r = self.uphp_request({"duration": server_filename})
        checked_duration = float(r.text)
        print("Server says video duration is", checked_duration)

        # Get thumbnails
        auto_thumbnails = self.uphp_request(
            {"thumbnails": server_filename}).json()

        thumbnail = kwargs.get("thumbnail", 0)

        # thumbnail is an auto index
        if isinstance(thumbnail, int):
            assert 0 <= thumbnail <= len(
                auto_thumbnails), "Thumbnail index is invalid"
            thumbnail = list(auto_thumbnails.keys())[thumbnail]

        # Thumbnail is path string
        elif isinstance(thumbnail, str):
            assert thumbnail and Path(thumbnail).exists(), "Thumbnail was a str but is not a valid path"
            thumbnail = self._upload_cthumb(thumbnail)

        # Unknown
        else:
            raise ValueError("Thumbnail argument is of unknown type")

        # Get the primary category
        if isinstance(category1, str):
            category1 = category1.strip()
            if category1.isnumeric():
                category1 = int(category1)
            else:
                category1 = self.categories1[category1]
        assert isinstance(
            category1, (int, float)), f"Primary category must be number or str name, got {type(category1)}"

        # Get the secondary category, but allow None
        category2 = kwargs.get("category2")
        if isinstance(category2, str):
            category2 = category2.strip()
            if category2.isnumeric():
                category2 = int(category1)
            else:
                category2 = self.categories2[category2]
        assert isinstance(
            category2, (int, float)) or category2 is None, f"Secondary category must be number or str name, got {type(category1)}"

        # Publish the upload
        updata = {
            "title": title,
            "description": kwargs.get("description", ""),
            "video[]": server_filename,
            "featured": "6",  # Never seems to change
            "rights": "1",
            "terms": "1",
            "facebookUpload": "",
            "vimeoUpload": "",
            "infoWho": kwargs.get("info_who", ""),
            "infoWhen": kwargs.get("info_when", ""),
            "infoWhere": kwargs.get("info_where", ""),
            "infoExtUser": kwargs.get("info_ext_user", ""),
            "tags": kwargs.get("tags", ""),
            "channelId": str(self.ensure_valid_channel_id(kwargs.get("channel_id", 0))),
            "siteChannelId": str(category1),
            "mediaChannelId": str(category2),
            "isGamblingRelated": "false",
            "set_default_channel_id": "0",  # Set to 1 to "Set this channel as default" on Rumble
            # Scheduled visibility takes precedent over visibility setting
            "visibility": kwargs.get("visibility", "public") if not kwargs.get("scheduled_publish") else "private",
            "availability": kwargs.get("availability", "free"),
            "file_meta": {
                "name": video_path.name,  # File name
                # Timestamp file was modified, miliseconds
                "modified": int(video_path.stat().st_mtime * 1000),
                "size": self.__cur_file_size,  # Exact length of entire MP4 file in bytes
                "type": mimetypes.guess_file_type(file_path)[0],
                "time_start": start_time,  # Timestamp file started uploading, miliseconds
                "speed": int(self.__cur_file_size / (end_time - start_time) * 1000),
                "num_chunks": self.__cur_num_chunks,
                "time_end": end_time,  # Timestamp we finished uploading, miliseconds
            },
            "schedulerDatetime": utils.form_timestamp(kwargs.get("scheduled_publish")) if kwargs.get("scheduled_publish") else "",
            "thumb": str(thumbnail),
        }

        print("Publishing uploaded video")
        r = self.uphp_request(
            {"form": "1"},
            data=updata,
            method="POST",
        )

        # Extract the json from the response HTML, and return it as an JSONObj derivative
        stage1 = r.text.split("uf.response.setSuccess({")[1].split("</script>")[0]
        stage2 = stage1[:stage1.rfind("}")]
        return UploadResponse(stage2)
