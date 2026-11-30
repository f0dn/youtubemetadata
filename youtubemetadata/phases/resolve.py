"""Phase 1 — resolve a playlist into album-backed song metadata."""

import re

from youtubemetadata.models import (
    Album,
    AlbumRef,
    PlaylistResolution,
    SongCredits,
    Track,
    TrackEntry,
)
from youtubemetadata.services import YouTubeMusicService, is_music_video
from youtubemetadata.utils import extract_playlist_id, extract_video_id


def _normalize_title(title: str | None) -> str:
    """Normalize a title for fuzzy album-track matching (lowercase, alphanumeric only).

    Parentheticals are ignored — but only when they carry an album version tag (e.g.
    "(Deluxe Version)"); otherwise the title is used as-is.
    """
    if not title:
        return ""
    version, clean = _split_album_version(title)
    cleaned = clean if version else title.strip()
    return re.sub(r"[^a-z0-9]+", "", cleaned.lower())


def _split_album_version(album_nm: str | None) -> tuple[str | None, str]:
    """Split an album-version tag from the album name.

    The version is only considered when it appears in parentheses, e.g.
    "Song (Deluxe Version)" -> ("Deluxe", "Song"). Returns (version, clean_name).
    """
    if not album_nm:
        return None, ""
    clean = album_nm.strip()
    version = None
    m = re.search(r"\(([^)]*)\)", clean)
    if m:
        inner = m.group(1).lower()
        for kw in (
            "deluxe",
            "remastered",
            "anniversary",
            "expanded",
            "bonus",
            "acoustic",
            "live",
            "mono",
            "stereo",
            "single",
            "mix",
            "edit",
            "instrumental",
            "demo",
            "orchestral",
            "piano",
            "strings",
            "a cappella",
            "cappella",
        ):
            if kw in inner:
                version = kw.capitalize()
                break
        clean = clean[: m.start()].strip() if version else album_nm.strip()
    if version is None:
        # keep parentheticals that do not carry a version tag (e.g. "(Acoustic Mix)")
        clean = album_nm.strip()
    return version, clean or album_nm.strip()


def _fetch_albums(
    svc: YouTubeMusicService, album_ids: set[str]
) -> tuple[
    dict[str, Album | None],
    dict[str, list[Track]],
    dict[str, Track],
    dict[str, str],
    set[str],
]:
    """Fetch every album of ``album_ids`` (skipping failures) plus their audio tracks.

    Returns ``(albums, album_tracks, track_albums, album_track_lists, album_zero_based)``
    where ``album_tracks`` maps a videoId to its album track and ``track_albums`` maps a
    videoId to the album it belongs to.
    """
    albums: dict[str, Album | None] = {}
    album_track_lists: dict[str, list[Track]] = {}
    album_tracks: dict[str, Track] = {}
    track_albums: dict[str, str] = {}
    album_zero_based: set[str] = set()
    ordered_ids = sorted(album_ids)
    for i, aid in enumerate(ordered_ids, 1):
        try:
            album = svc.get_album(aid)
            albums[aid] = album
            artists = ", ".join(a.name or "" for a in album.artists if a.name)
            print(f"  [{i}/{len(ordered_ids)}] ✓ {aid}  {album.title or 'Unknown'} — {artists}")
        except Exception as e:
            albums[aid] = None
            print(f"  [{i}/{len(ordered_ids)}] ✗ {aid}  {e}")

    for aid, album in sorted(albums.items()):
        if album is None:
            continue
        ats = svc.get_album_audio_tracks(album)
        album_track_lists[aid] = ats
        for at in ats:
            if at.videoId:
                album_tracks[at.videoId] = at
                track_albums[at.videoId] = aid

    for aid, ats in sorted(album_track_lists.items()):
        numbers = [at.trackNumber for at in ats if at.trackNumber is not None]
        if numbers and min(numbers) == 0:
            album_zero_based.add(aid)

    return albums, album_track_lists, album_tracks, track_albums, album_zero_based


def phase_resolve(
    playlist_url: str, service: YouTubeMusicService | None = None
) -> PlaylistResolution:
    """Collect all albums of a playlist and save (cache) every song that is also in it.

    Every song of every resolved album is part of the resolution — not just the songs the
    playlist happens to feature: a playlist holding 2 songs from 2 albums resolves to all
    songs of both albums (each album is saved in full).

    Music videos encountered along the way are swapped for their actual audio track.
    """
    svc = service or YouTubeMusicService()

    playlist_id: str | None = None
    song_video_id = ""
    tracks: list[Track] = []
    album: Album | None = None
    forced_album_id: str | None = None
    try:
        playlist_id = extract_playlist_id(playlist_url)
    except ValueError:
        playlist_id = None

    if playlist_id is not None:
        playlist = svc.get_playlist(playlist_id)
        print(f"resolving playlist: {playlist.title or 'Unknown'} ({playlist_id})")
        tracks = playlist.tracks
    else:
        # any other youtube url (song / album / bare video) — a song resolves to its album
        song_video_id = extract_video_id(playlist_url) or ""
        album = svc.get_song_album(song_video_id) if song_video_id else None
        if album is None and not song_video_id:
            # album-style url (e.g. /album/MPREb_...) — fetch the album directly
            for seg in playlist_url.split("/"):
                if seg.startswith("MPRE"):
                    album = svc.get_album(seg)
                    break
        if album is not None and album.id:
            print(f"resolving song album: {album.title or 'Unknown'} ({album.id})")
            forced_album_id = album.id
            tracks = [t for t in (svc.get_album_audio_tracks(album) or []) if t and t.videoId]
        else:
            print(f"resolving song: {song_video_id or playlist_url}")
            tracks = [Track(videoId=song_video_id or None, title=song_video_id or "Unknown")]

    album_ids: set[str] = set()
    if forced_album_id:
        album_ids = {forced_album_id}
    else:
        for t in tracks:
            if t.album and getattr(t.album, "id", None):
                album_ids.add(t.album.id)

    print(f"\n{'=' * 60}")
    print(f"PHASE 1 — Resolve albums  ({len(album_ids)} album(s))")
    print(f"{'=' * 60}")

    albums, album_track_lists, album_tracks, track_albums, album_zero_based = _fetch_albums(
        svc, album_ids
    )

    print(f"\nResolving tracks from albums  ({len(album_ids)} album(s))")

    # go straight to the albums: every song of a resolved album becomes a resolution entry
    # (playlist tracks are album tracks anyway), so each album resolves to all of its songs;
    # playlist leftovers without a usable album (singles, failed album fetches) come last
    sources: list[Track] = []
    seen: set[str] = set()
    if not album_ids:
        # bare song url without a resolvable album — resolve the video directly
        for t in tracks:
            if t.videoId and t.videoId not in seen:
                sources.append(t)
                seen.add(t.videoId)
    else:
        for aid in sorted(albums):
            for at in album_track_lists.get(aid) or []:
                if at.videoId and at.videoId not in seen:
                    sources.append(at)
                    seen.add(at.videoId)
        for t in tracks:
            if t.videoId and t.videoId not in seen:
                sources.append(t)
                seen.add(t.videoId)

    entries: list[TrackEntry] = []
    processed: set[str] = set()

    for idx, t in enumerate(sources, 1):
        vid = t.videoId
        if vid and vid in processed:
            continue

        print(f"  [{idx}/{len(sources)}] ✓ {t.title}  ({vid})")
        track = album_tracks.get(vid) or t

        audio_vid = vid
        is_music = is_music_video(track)
        music_video_of = None
        src = track

        if is_music:
            # music videos (e.g. MUSIC_VIDEO_TYPE_OMV) are not audio tracks — swap for the
            # actual audio track (MUSIC_VIDEO_TYPE_ATV) via the watch page related list
            print(f"  [{idx}/{len(sources)}] ♪ music video → audio track  {vid}  {t.title}")
            related = svc.get_music_video_audio(
                vid, t.title, t.artists[0].name if t.artists else None
            )
            if related is not None and related.videoId:
                src = related
                audio_vid = related.videoId
                music_video_of = vid
                print(
                    f"  [{idx}/{len(sources)}] ♪ music video → audio track  {vid}  {t.title}  →  {audio_vid}"
                )

        processed.add(vid)
        if audio_vid and audio_vid not in processed:
            processed.add(audio_vid)

        artists = [a.name or "" for a in src.artists]
        artist_names = [a for a in artists if a]
        artist = artist_names[0] if artist_names else "Unknown"

        raw_album = src.album
        album_nm = (
            raw_album.name
            if isinstance(raw_album, AlbumRef)
            else (raw_album if isinstance(raw_album, str) else None)
        )
        album_art = None
        album_description = None
        year = None
        track_tot = None
        track_no = None
        aid = track_albums.get(audio_vid) or track_albums.get(vid or "")
        if not aid and isinstance(t.album, AlbumRef):
            # playlist tracks reference their album via an AlbumRef even when the videoId
            # is not part of the fetched album track list (e.g. album-version swaps)
            aid = t.album.id
        album = albums.get(aid) if aid else None
        if album is not None:
            album_nm = album.title or album_nm
            album_art = [a.name for a in album.artists if a.name] or [artist]
            album_description = album.description
            year = album.year
            track_tot = album.trackCount
            # the audio track (ATV) may not be an album track itself, so fall back to the
            # music video (OMV) track for the shared metadata (e.g. track number); track
            # numbers come from the album's track list (audio playlist items carry none)
            track_base = 1 if aid in album_zero_based else 0
            album_ats = album.tracks or []
            for at in album_ats:
                if at.videoId not in (audio_vid, vid):
                    continue
                if at.trackNumber is not None:
                    track_no = at.trackNumber + track_base
                    break
            if track_no is None and src.title:
                # fall back to matching the album track by normalized title when the
                # videoId is not part of the album track list
                target = _normalize_title(src.title)
                for at in album_ats:
                    if at.trackNumber is not None and _normalize_title(at.title) == target:
                        track_no = at.trackNumber + track_base
                        break

        # cache the full song metadata (credits / player details) for the audio track we keep
        sid = src.creditsBrowseId or t.creditsBrowseId or audio_vid or ""
        song_credits = None
        if sid:
            try:
                song_credits = svc.get_song(sid)
            except Exception as e:
                print(f"  [{idx}/{len(sources)}] ✗ song {audio_vid}  {e}")

        # a track can list a single artist while the song credits list several
        # (e.g. "Empire State of Mind" — Jay-Z + Alicia Keys); prefer the credits then
        if len(artist_names) <= 1 and isinstance(song_credits, SongCredits):
            performed = song_credits.performed_by
            credit_names = [n for n in (performed.data if performed else []) if n]
            if len(credit_names) > len(artist_names):
                artist_names = credit_names
                artist = artist_names[0]

        written_by: list[str] = []
        produced_by: list[str] = []
        if isinstance(song_credits, SongCredits):
            written_by = [
                n for n in (song_credits.written_by.data if song_credits.written_by else []) if n
            ]
            produced_by = [
                n for n in (song_credits.produced_by.data if song_credits.produced_by else []) if n
            ]

        album_version, album_nm = _split_album_version(album_nm)

        entries.append(
            TrackEntry(
                index=idx,
                videoId=audio_vid or "",
                title=src.title or t.title or "Unknown",
                artist=artist,
                artists=artist_names,
                album=album_nm or "Unknown",
                albumId=aid or None,
                albumArtist=list(album_art) if album_art else [artist],
                albumDescription=album_description,
                trackNumber=track_no,
                trackTotal=track_tot,
                year=year,
                duration=src.duration or t.duration,
                durationSeconds=src.duration_seconds or t.duration_seconds,
                isExplicit=bool(src.isExplicit or t.isExplicit),
                isAvailable=src.isAvailable or t.isAvailable,
                videoType=src.videoType or t.videoType,
                isMusicVideo=is_music,
                musicVideoOf=music_video_of,
                creditsBrowseId=src.creditsBrowseId or t.creditsBrowseId,
                writtenBy=written_by,
                producedBy=produced_by,
                albumVersion=album_version,
            )
        )

    source_title = (
        playlist.title if playlist_id is not None else (album.title if album is not None else None)
    )
    resolution = PlaylistResolution(
        playlistId=playlist_id or song_video_id or "unknown",
        playlistTitle=source_title or "Unknown",
        totalTracks=len(entries),
        uniqueAlbums=len(album_ids),
        tracks=entries,
    )

    # quick summary
    with_no_album = sum(1 for m in resolution.tracks if m.trackNumber is None)
    music_vids = sum(1 for m in resolution.tracks if m.isMusicVideo)
    print(
        f"\nResolved  : {len(resolution.tracks) - with_no_album}/{len(resolution.tracks)} "
        f"have track numbers"
    )
    if with_no_album:
        print(
            f"  ⚠  {with_no_album} tracks missing album/track# "
            f"(likely singles, uploads, or unavailable)"
        )
    if music_vids:
        print(f"  ♪  {music_vids} track(s) were music videos — swapped for audio tracks")

    return resolution
