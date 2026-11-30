# YouTube Metadata Enhancer

Include proper song metadata in YouTube Music.

## Usage

Resolve a playlist, fetch lyrics and download tagged audio into a
[Navidrome](https://navidrome.org) music library:

```bash
python -m youtubemetadata.pipeline <youtube_url> <library_path>
```

Any YouTube url works: a playlist, an album or a single song. A song resolves to the
album it belongs to and the whole album is then saved.

For example:

```bash
python -m youtubemetadata.pipeline "https://music.youtube.com/playlist?list=PLGuOJ7hPNiJA" /path/to/navidrome/library
```

The CLI runs the full flow:

1. **resolve** — collect all albums of the playlist (or of a song's album) and pick the songs
2. **lyrics** — fetch lyrics for the resolved tracks (optional)
3. **download** — download the audio of the resolved tracks via `yt-dlp`
4. **library** — write the tracks into a Navidrome-compatible library at the given path
   (artist / album / song directory structure + audio file tags)
