"""Tests for the YouTube Music service helpers."""

from unittest.mock import patch

from youtubemetadata.models import Album, SongPlayback, Track
from youtubemetadata.services import YouTubeMusicService, is_music_video


def _song_playback(channel_id: str | None) -> SongPlayback:
    return SongPlayback.model_validate(
        {
            "videoDetails": {"videoId": "v1", "channelId": channel_id, "author": "Artist"},
        }
    )


def test_get_song_album_returns_album_containing_the_song() -> None:
    svc = YouTubeMusicService()
    album = Album.model_validate(
        {
            "title": "Album One",
            "type": "Album",
            "year": "2009",
            "trackCount": 2,
            "duration": "8:00",
            "duration_seconds": 480,
            "audioPlaylistId": "OLAK5uy_abc",
            "artists": [{"name": "Jay-Z", "id": "UCjayz"}],
            "tracks": [
                {
                    "videoId": "esom",
                    "title": "Empire State of Mind",
                    "artists": [{"name": "Jay-Z", "id": "UCjayz"}],
                    "album": {"name": "Album One", "id": "MPREb_123"},
                    "duration": "4:00",
                    "duration_seconds": 240,
                    "trackNumber": 1,
                    "isAvailable": True,
                    "isExplicit": False,
                    "videoType": "MUSIC_VIDEO_TYPE_ATV",
                    "creditsBrowseId": "MPTCesom",
                },
            ],
        }
    )
    with (
        patch.object(svc, "get_song", return_value=_song_playback("UCjayz")) as mock_song,
        patch.object(svc.yt, "get_artist") as mock_artist,
        patch.object(svc, "get_album", return_value=album) as mock_album,
    ):
        mock_artist.return_value = {
            "albums": {"results": [{"browseId": "MPREb_123", "title": "Album One"}]}
        }
        assert svc.get_song_album("esom") == album
    mock_song.assert_called_once_with("esom")
    mock_artist.assert_called_once_with("UCjayz")
    mock_album.assert_called_once()


def test_get_song_album_returns_none_when_no_album_matches() -> None:
    svc = YouTubeMusicService()
    with (
        patch.object(svc, "get_song", return_value=_song_playback("UCjayz")),
        patch.object(svc.yt, "get_artist") as mock_artist,
        patch.object(svc, "get_album", return_value=None),
    ):
        mock_artist.return_value = {"albums": {"results": []}}
        assert svc.get_song_album("unknown") is None


def test_is_music_video_official_source_music_is_audio() -> None:
    track = Track.model_validate(
        {
            "videoId": "v1",
            "title": "Song",
            "videoType": "MUSIC_VIDEO_TYPE_OFFICIAL_SOURCE_MUSIC",
        }
    )
    assert is_music_video(track) is False


def test_is_music_video_atv_is_audio() -> None:
    track = Track.model_validate(
        {"videoId": "v1", "title": "Song", "videoType": "MUSIC_VIDEO_TYPE_ATV"}
    )
    assert is_music_video(track) is False


def test_is_music_video_omv_is_music_video() -> None:
    track = Track.model_validate(
        {"videoId": "v1", "title": "Song", "videoType": "MUSIC_VIDEO_TYPE_OMV"}
    )
    assert is_music_video(track) is True


def test_is_music_video_without_type_is_not_music_video() -> None:
    track = Track.model_validate({"videoId": "v1", "title": "Song"})
    assert is_music_video(track) is False
