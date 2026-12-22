<p align="center"><img src="assets/logo.png" alt="plundr" width="640"></p>

# plundr

A terminal menu that downloads videos from streaming sites and files them where your media server expects them.

[Install](#install) · [Quick start](#quick-start) · [Configuration](#configuration) · [Troubleshooting](#troubleshooting) · [Report a bug](https://github.com/T9Tuco/plundr/issues)

You paste a link. plundr follows the redirects, finds the real stream, downloads it with yt-dlp in the background and copies the finished file to your [Jellyfin](https://jellyfin.org) folder. Movies and whole series work. It runs fine over ssh.

[![License](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.11%2B-blue.svg)](https://www.python.org)
[![Status](https://img.shields.io/badge/status-homelab-lightgrey.svg)](#read-this-first)

## Read this first

* Only download what you are allowed to keep. Downloading from streaming sites can break their terms and, depending on the content and your country, copyright law. That is your decision and your responsibility.
* plundr imitates a browser on pages that were never meant to be scripted. Those pages change without notice, so it will break now and then.
* The five newer hosters (Doodstream, Filemoon, Luluvdo, Vidmoly, Vidoza) were written against the usual page layouts and tested on made up pages. Treat each as unproven until it has worked on a real link. Filemoon now runs as Byse, which mostly demands a browser check before playback. plundr does not get around that, so those links fail and the fallback moves on.
* It was written for one homelab. It runs as root (it uses `systemd-run`), expects passwordless ssh to the media server, and keeps its paths and hosts as constants at the top of `movie.py`. There is no config file. No warranty.

## What you get

* Movies: paste an embed link or a movie page, pick a hoster (or let plundr choose), pick the audio track, done.
* Series: paste a series page, plundr analyses it, shows seasons and episodes, and downloads what you select.
* Queues: paste several movie links at once and they run one after another.
* Hoster fallback: if a hoster fails, the next one is tried. The language is never switched silently.
* Background jobs: every download is its own systemd unit, so closing the terminal does not stop it.
* Retry: failed jobs, or only the failed items of a queue, can be started again.
* Jellyfin-ready names: `Show (2020)/Season 01/Show (2020) S01E02 - Title.mp4`.
* Dry run hosts that make a tiny clip, so you can test the whole chain offline.

Supported hosters: VOE, Vidoza, Filemoon/Byse (only pages that serve the stream openly), Vidmoly, Luluvdo and Doodstream.

## Requirements

* Linux with systemd, run as root
* Python 3.11 or newer
* [ffmpeg](https://ffmpeg.org), [yt-dlp](https://github.com/yt-dlp/yt-dlp) and less
* `ssh` and `scp` with key login to your media server (not needed for "local only")
* Optional: Node.js 18 or newer and `npm install` in `jsrender`, for pages that build their content with scripts (chromium also works)
* A terminal of at least 88 columns by 26 rows shows the full logo. Smaller ones get a compact header and numbered menus. Truecolor looks best, 256 colours works too.

## Install

```
git clone https://github.com/t9tuco/plundr /root/voedl
cd /root/voedl
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
./install.sh
```

`install.sh` links `plundr` and `movie` (the same program) into `/usr/local/bin`. The first line of `movie.py` points at `/root/voedl/.venv/bin/python`. If your checkout is somewhere else, change it.

Before the first real use, open `movie.py` and set the constants described under [Configuration](#configuration).

## Quick start

```
plundr
```

1. Choose **New download**.
2. Choose **Movie** or **Series**.
3. Paste a link.
4. Answer the questions (hoster, file name, audio track, destination).
5. You are back in the menu and the download runs on its own. Watch it under **Jobs**.

To try everything without touching the internet, paste `movie.test` as a movie link, or `series.test` as a series link. See [Dry run](#dry-run).

Other commands:

| command | does |
|---|---|
| `plundr` | open the menu |
| `plundr --resolve <link>` | print the title and audio tracks of a link, nothing else |

## Movie or Series

| choose | when | paste |
|---|---|---|
| Movie | the page or link plays one video | an embed link, a movie page with a list of hosters, or several links separated by spaces |
| Series | the page lists seasons and episodes | exactly one series page link |

If you paste a series page under Movie, or a single video page under Series, plundr tells you to use the other one.

### Movie

1. **Hoster.** For a movie page you see `Automatic, <language>` entries and every hoster row. Automatic tries the hosters in ranking order for that language.
2. **File name.** Add the year so Jellyfin finds it, like `Movie (2004)`.
3. **Audio track.** Asked only when the stream has more than one.
4. **Destination.** The Jellyfin movies folder, local only, or both. After a successful copy to the server the local file is removed. With "both" it stays.

### Series

1. plundr reads the page and works out the seasons and episodes from its structure (link patterns, headings, tabs, dropdowns, season pages, pagination and data embedded in scripts). It does not depend on site names.
2. It shows how many seasons and episodes it found, how many per season, and any gaps it noticed.
3. Nothing starts until you confirm. The screen offers:
   * **Yes, download N episodes**
   * **Choose episodes**
   * **Change name, language or destination**
   * **Cancel**
4. Episode selection accepts `all`, `s1`, `s1-2`, `s1e3`, `s1e2-4`, or a mix like `s1e1-2, s2`. The default is `all`.
5. All episodes go into one queue and land in `Show (2020)/Season 01/...` below the TV folder.

If the page shows nothing without scripts, plundr runs its scripts in a sandboxed script engine and tries again. See [Script rendering](#script-rendering).

Pages that load their episodes with JavaScript are read without a browser first: plundr looks into the page's scripts for data feeds on the same site (paths like /api/.../episodes), fetches a few of them and reads the episode lists from the JSON. Without a usable feed it renders the page if a browser is installed.

Before that it looks at the sitemap of the site (robots.txt and sitemap.xml) for episode links under the same series folder. If a site shows a browser check instead of the page, plundr stops and says so, it does not work around that.

If plundr still cannot read the page, it asks you for the link of one episode. It then looks for an episode list on that page and on the pages above it, and as a last step it counts the episode and season numbers in the link upwards and checks which pages exist. Episodes found that way are marked as guessed on the confirmation screen.

## Queues

Several movie links in one go, separated by spaces, become one queue. A series is always a queue. The queue works through the items in order, logs `[n/total] name` for each and ends with `QUEUE DONE: X ok, Y failed`. One failed item does not stop the rest. If the item names collide, plundr numbers them (`Name 2`).

Limits: all links in a queue share one destination and one language choice for page links. A series overview page cannot be mixed into a movie queue, and the dry run hosts work with a single link only.

## Hoster fallback and ranking

When you pick Automatic, plundr sorts the hosters for your language and tries them one by one until one works, up to six attempts. The default order is:

```
VOE, Vidoza, Filemoon, Vidmoly, Luluvdo, Doodstream
```

Within a hoster, HD comes before SD. Hosters not in the list go last. Aliases are understood, for example `dood`, `d000d` and `ds2play` all count as Doodstream.

The language is a hard rule. Only hosters in the language you picked are tried, and plundr never silently falls back to another one. If every hoster fails you get one error that lists each failure.

Change the order with `HOSTER_RANKING` in `movie.py`.

## Resume and retry

* A download that goes silent for three minutes is restarted, up to three attempts. Missing stream fragments count as a failure instead of leaving holes in the file.
* A failed or cancelled download keeps its partial files, and yt-dlp runs with `--continue`, so a download started again with the same name picks up where it stopped.
* **Retry** in the jobs screen starts the job again, but it deletes old partial files first, so a retried download starts clean.
* Retrying a queue only redoes the items that are not marked `DONE` in its log.

## Jobs screen

Main menu, **Jobs**. Newest first, one row per job with state, percentage, time and name.

| state | meaning |
|---|---|
| running | the systemd unit is active |
| done | everything finished |
| partial | a queue with some failed and some finished items |
| failed | nothing finished |
| cancelled | you cancelled it |

Open a job for these actions:

| action | when |
|---|---|
| View log | always, opens in `less` |
| Follow live | running |
| Cancel | running |
| Retry | failed, partial, cancelled |
| Remove | not running |

**Clear finished (keep newest 10)** tidies up the list. **Logs** in the main menu lists the raw logs and lets you open or follow them. While jobs run, the menu header shows how many and the latest progress.

## Dry run

| paste | under | what happens |
|---|---|---|
| `movie.test` | Movie | a fake site with two hosters and two audio tracks, and an eight second clip made by ffmpeg |
| `series.test` | Series | a fake show with two seasons and five episodes |

Dry runs go to test folders (`movies-test`, `tv-test`) and to a `test` folder below your local folder, never into your library. Use them to check the whole chain from the menu to the copy.

## Script rendering

Some series pages build their content with JavaScript. If plundr finds no episodes in the plain page, it runs the page's scripts in a small script engine (Node.js with jsdom, about 17 MB, no browser needed) and analyses the resulting page.

Install it once:

```
cd jsrender && npm install
```

Page scripts are untrusted code, so plundr runs the engine inside a locked down systemd unit: no capabilities, a read-only filesystem, no access to your home folder, a memory cap, and no access to private network ranges (your LAN and localhost), only the internet and the DNS server. This needs root and systemd. Without it plundr refuses to run page scripts. `PLUNDR_JS_SANDBOX=off` turns the sandbox off, only do that for pages you trust.

If the script engine is missing, plundr falls back to a headless Chromium-style browser when one is installed (`chromium`, `chromium-browser`, `google-chrome`, `google-chrome-stable` or `chrome`). To pick a specific one:

```
PLUNDR_BROWSER=/usr/bin/my-chromium plundr
```

Scripts that need real layout, canvas, video playback or logins will not work in the script engine.

## Vimeo and logged in pages

Vimeo links work in Movie mode. plundr asks yt-dlp for the title and lets yt-dlp download the page directly. Some videos need a login, then yt-dlp says so. In that case export your own cookies from a browser where you are logged in (the "Get cookies.txt" kind of extension) into a file and point plundr at it:

```
PLUNDR_COOKIES=/path/to/cookies.txt plundr
```

Keep that file private, it is as good as your login.

## Where things go

| what | where |
|---|---|
| downloads before the copy | `LOCAL_DIR` |
| job specs, logs | `LOG_DIR`, one `movie-<date>-<id>.json` and `.log` per job |
| movies on the server | `REMOTE_DIR/<name>/` |
| series on the server | `REMOTE_SERIES_DIR/<Show (Year)>/Season NN/` |
| dry runs | `REMOTE_TEST_DIR`, `REMOTE_SERIES_TEST_DIR` |

The main menu has **Change local folder** for the current session.

## Configuration

Edit the constants at the top of `movie.py`.

| constant | meaning |
|---|---|
| `LOCAL_DIR` | where downloads land first |
| `HDD_MOUNT` | mount point that must be mounted before anything is written |
| `LOG_DIR` | job logs and specs |
| `REMOTE_HOST` | the media server, reached with ssh and scp (BatchMode, so keys only) |
| `REMOTE_DIR`, `REMOTE_SERIES_DIR` | movie and series folders on the server |
| `REMOTE_TEST_DIR`, `REMOTE_SERIES_TEST_DIR` | folders for the dry runs |
| `HOSTER_RANKING` | the order hosters are tried in |

Environment variables:

| variable | effect |
|---|---|
| `NO_COLOR=1` | plain text |
| `MOVIE_NOANIM=1` | no animations |
| `TERM=dumb` | plain text |
| `PLUNDR_BROWSER` | browser binary for rendering |
| `PLUNDR_COOKIES` | cookies.txt passed to yt-dlp for pages that need a login |

## Keys

| key | does |
|---|---|
| arrows, j, k, tab | move |
| enter | select |
| 1 to 9 | jump to an entry and select it |
| esc | one step back, on the main menu it leaves |
| ctrl+c | back to the main menu, on the main menu it leaves |
| ctrl+d | leave from anywhere |

Any key skips the intro. Long lists scroll and resizing redraws the screen.

## Troubleshooting

| problem | try |
|---|---|
| "no seasons and episodes found" | the page may need scripts. Install the script engine (`cd jsrender && npm install`). Or the page is a single video, use Movie. |
| "this page plays a video directly" | use Movie, not Series |
| "no hosters found on one of the pages" | a series overview must be pasted alone under Series |
| "ffmpeg is missing" | install ffmpeg |
| a hoster stops working | the site changed. Try another hoster from the list, or update plundr |
| "could not create the target folder" or "scp failed" | check that ssh to `REMOTE_HOST` works without a password |
| file is local but not in Jellyfin | rescan the library in Jellyfin |
| job vanished after a reboot | check **Logs**, then **Retry** from **Jobs** |

## How it works

A movie page lists hosters as rows of chips, each with a token. plundr posts the token to the page's mint endpoint, gets an embed link and follows redirects until the player appears. VOE ships its config as a scrambled blob, which plundr decodes itself. The other hosters are read from their player pages (Doodstream builds a signed URL from a `pass_md5` call, the rest hide a jwplayer config, sometimes in a packed script). Anything that is not an http link is rejected before it reaches yt-dlp.

yt-dlp does the download. Each job is a transient unit started with `systemd-run`, so one failing job cannot touch another. The UI is plain ANSI escape codes on the alternate screen, no curses.

| file | role |
|---|---|
| `movie.py` | link handling, download, copy, menus |
| `theme.py` | screens, keys, animations, progress bar |
| `hosters.py` | extractors for all hosters except VOE |
| `fallback.py` | hoster ranking and try-the-next logic |
| `series.py` | episode selection, Jellyfin names |
| `analyze.py`, `structure.py`, `embedded.py`, `valued.py` | find seasons and episodes on unknown page layouts |
| `render.py` | optional headless browser rendering |
| `queue_runner.py` | queues, subfolders, retry specs |
| `jobs.py` | job states, progress, cancel, cleanup |
| `skull.py` | skull, bones and lettering |
| `tools/render_logo.py` | regenerates `assets/logo.png` |

## Tests

```
python3 -m unittest discover -s tests
```

The tests cover decoding, redirects, page parsing, hosters, fallback, series, queues, jobs, file names, the yt-dlp command, keys, layout and the renderers. `tests/fakesite.py` serves movie and series pages on 127.0.0.1, so the whole chain including a real yt-dlp download runs without the internet. Those tests need ffmpeg.

## Credits

The heavy lifting is done by [yt-dlp](https://github.com/yt-dlp/yt-dlp) and [ffmpeg](https://ffmpeg.org). Jellyfin is the reason any of this exists.

## License

MIT, see [LICENSE](LICENSE).
