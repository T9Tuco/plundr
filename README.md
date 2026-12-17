<p align="center"><img src="assets/logo.png" alt="plundr" width="640"></p>

# plundr
you found a video you are allowed to keep. the site hides it behind four redirects, a token handshake and a player that wants you to click three things and close two popups. you want it in your Jellyfin library by dinner, not in a browser tab you will forget about until the next reboot.

plundr does the redirect dance for you, pulls the stream down with yt-dlp and ships the file to the machine that runs your media server, while a skull with glowing eyes watches over it. it does not help, but it looks great and works over ssh.

[![License](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.11%2B-blue.svg)](https://www.python.org)
[![Status](https://img.shields.io/badge/status-homelab-lightgrey.svg)](#the-part-you-should-read-first)

## what it does
* takes an embed link or a movie page that lists hosters, and lets you pick one
* knows six hosters: VOE, Doodstream, Filemoon, Luluvdo, Vidmoly and Vidoza
* walks the redirects, unscrambles the player payload and finds the real stream
* offers the audio tracks when the stream has several
* analyses a series page on its own, even when it only links to season pages, and shows the seasons, the episodes per season and the total with any gaps it noticed, then waits for your yes
* downloads series: paste a series page, pick `all`, `s1`, `s1e2-4` or a mix, and every episode lands in `Show (2020)/Season 01/Show (2020) S01E02 - Title.mp4` where Jellyfin finds it
* takes several links at once and works them off one after another in a single queue
* tries the next hoster on its own when one fails, in the order VOE, Vidoza, Filemoon, Vidmoly, Luluvdo, Doodstream, and never silently switches the language
* downloads in the background as its own systemd unit, so closing the terminal does not kill the job
* resumes interrupted downloads and retries failed jobs, or only the failed episodes of a queue
* copies the finished file to your Jellyfin folder over scp, keeps it local, or does both
* has a jobs screen with progress, cancel, retry and cleanup, plus one log per job, readable from the menu
* has a dry run host that makes a tiny clip, so you can test the whole chain without downloading a movie

## the menus
the logo stays on top and only the current step is shown. any key skips the intro.

| key | does |
|---|---|
| arrows, j, k, tab | move |
| enter | select |
| 1 to 9 | jump to an entry and select it |
| esc | one step back, on the main menu it leaves |
| ctrl+c | back to the main menu, on the main menu it leaves |
| ctrl+d | leave from anywhere |

long lists scroll, a log opens in less, and resizing the window redraws the screen.

## how it works
a movie page lists its hosters as rows of chips and every chip carries a token. plundr posts that token to the mint endpoint of the page, gets an embed link back and follows the redirects until the player page shows up. the player ships its config as a scrambled blob (rot13, base64, a character shift, a reversal, base64 again), which plundr unscrambles to find the stream address. the other five hosters are read from their player pages: Doodstream builds its signed url from a `pass_md5` call, the rest hide a jwplayer config, sometimes inside a packed script, and plundr unpacks it and takes the hls or mp4 address. a player inside an iframe is followed. anything that is not an http link is rejected before it gets near yt-dlp.

the stream goes to yt-dlp. progress comes from a custom progress template and lands in a log file. every download is its own transient unit started with systemd-run, so the menu stays free and one failing job cannot touch another. a job that fails exits with 1 and cleans up its partial files.

the interface is plain ANSI escape codes on the alternate screen, no curses. the skull, the crossed bones and the lettering are rendered from small height maps lit from the upper left and drawn as half block characters, two pixels per cell. the eyes pulse, the jaw chatters now and then and a shine runs over the letters.

* `movie.py` link handling, download, copy, jobs, menus
* `theme.py` screens, keys, animations, progress bar, spinner
* `hosters.py` the extractors for every hoster except VOE, which `movie.py` decodes itself
* `fallback.py` hoster ranking and the try-the-next-one logic
* `series.py` series pages, episode selection and Jellyfin names
* `analyze.py` finds seasons and episodes on unknown page layouts and builds the confirmation overview. it works from structure, not from site names: link patterns, headings, tabs, dropdowns, season pages, pagination and data embedded in scripts
* `structure.py`, `embedded.py` and `valued.py` read the page tree, known data formats and any script data by its shape
* `queue_runner.py` queue jobs, subfolders and retry specs
* `jobs.py` job states, progress, cancel and cleanup
* `skull.py` the renderers for skull, bones and lettering
* `tools/render_logo.py` regenerates `assets/logo.png`

## the part you should read first
downloading from streaming sites can break their terms of service, and depending on the content and on where you live it can break copyright law. plundr is meant for videos you have the right to keep. what you point it at is your decision and your responsibility.

it also works by imitating a browser against pages that were never meant to be scripted. those pages change without notice, so expect it to break every now and then. the unscrambling step is the moving target, and the five newer extractors were written against the usual page layouts and only tested on made up pages, so treat them as unproven until each has worked on a real link. Filemoon in particular has been moving to an encrypted player api that plundr does not read yet.

it is young and written for one homelab. it runs as root because it uses systemd-run, it expects passwordless ssh to the media server, and the paths and the host are constants at the top of `movie.py`. there is no config file yet. the shebang points at `/root/voedl/.venv/bin/python`, so change it if your checkout lives somewhere else. no warranty.

## install
you need python 3.11 or newer, ffmpeg, yt-dlp, less and systemd. a terminal of at least 88 columns by 26 rows shows the full logo, smaller ones get a compact header and numbered menus and say so. truecolor looks best, 256 colours works too.

```
git clone http://192.168.68.51:3000/tucot9/plundr.git /root/voedl
cd /root/voedl
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
./install.sh
plundr
```

`install.sh` links `plundr` and `movie` into `/usr/local/bin`.

## use it
choose new download and first say whether it is a movie or a series. for a movie paste a link (or several, separated by spaces), pick a hoster or `Automatic`, check the file name (add the year so Jellyfin finds it, like `Movie (2004)`), pick the audio track and the destination: the Jellyfin folder, local only, or both. then you are back in the menu and the download runs on its own. `plundr --resolve <link>` only prints the title and audio tracks of a link.

for a series paste the page that lists the seasons and episodes. plundr analyses it, tells you how many seasons and episodes it found and how many per season, and starts only after you confirm. a page that plays a video directly belongs under movie.

## dry run
type `movie.test` instead of a link and plundr pretends to be a site: two hosters, two audio tracks and an eight second clip made by ffmpeg. `series.test` does the same for a series with two seasons and five episodes, choose series for it. the clips go to test folders next to your library (`movies-test` and `tv-test`), never into it. use them to check the whole chain from the menu to the copy.

## configure
the settings sit at the top of `movie.py`.

* `LOCAL_DIR` is where downloads land first
* `HDD_MOUNT` is a mount point that has to be mounted before anything is written below it
* `REMOTE_HOST`, `REMOTE_DIR` and `REMOTE_SERIES_DIR` are the media server and its movie and series folders
* `REMOTE_TEST_DIR` and `REMOTE_SERIES_TEST_DIR` are the folders used by the dry runs
* `HOSTER_RANKING` is the order in which hosters are tried
* `LOG_DIR` holds one log per job, named after its systemd unit

`NO_COLOR=1` gives plain text, `MOVIE_NOANIM=1` skips the animations, `TERM=dumb` gets plain text too. when the terminal is closed or killed, plundr puts it back the way it found it.

## tests
```
python3 -m unittest discover -s tests
```
the tests cover decoding, redirects, page parsing, hosters, fallback, series, queues, jobs, file names, the yt-dlp command, keys, layout and the renderers. a small fake streaming site in `tests/fakesite.py` serves movie and series pages in the VOE format on 127.0.0.1, so the whole chain including a real yt-dlp download runs without touching the internet. those tests need ffmpeg.

## the logo in plain text
```
        ______
     .-"      "-.
    /            \
   |              |
   |,  .-.  .-.  ,|      ____  _      _   _ _   _ ____  ____
   | )(__/  \__)( |     |  _ \| |    | | | | \ | |  _ \|  _ \
   |/     /\     \|     | |_) | |    | | | |  \| | | | | |_) |
   (_     ^^     _)     |  __/| |___ | |_| | |\  | |_| |  _ <
    \__|IIIIII|__/      |_|   |_____| \___/|_| \_|____/|_| \_\
     | \IIIIII/ |
     \          /
      `--------`        ~ plunder the seven seas of streaming ~
   .-.            .-.
  ( o )\        /( o )
   `-'  \      /  `-'
         \    /
          \  /
          /  \
   .-.   /    \   .-.
  ( o )_/      \_( o )
   `-'            `-'
```

## credits
the heavy lifting is done by [yt-dlp](https://github.com/yt-dlp/yt-dlp) and [ffmpeg](https://ffmpeg.org). Jellyfin is the reason any of this exists.

## license
MIT, see [LICENSE](LICENSE).
