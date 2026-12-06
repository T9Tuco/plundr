# plundr

you found a video you are allowed to keep. the site hides it behind four redirects, a token handshake and a player that wants you to click things. you want it sitting in your Jellyfin library by dinner, not in a browser tab you forgot about.

plundr does the redirect dance for you, pulls the stream down with yt-dlp and ships the file to the machine that runs your media server. a skull with glowing eyes supervises. it does not help, but it looks great.

## what it does

* takes a VOE embed link or a movie page that lists hosters and lets you pick one
* walks the redirects, reads the player payload and finds the real stream
* lets you choose the audio track when the stream has several
* downloads in the background through systemd, so closing the terminal does not kill the job
* copies the finished file to your Jellyfin folder over scp, keeps it local, or does both
* shows running downloads live under the logo and keeps one log per job
* has a dry run host that makes a tiny clip, so you can test everything without downloading a movie

## how it works

a movie page lists its hosters as rows of chips and every chip carries a token. plundr posts that token to the mint endpoint of the page, gets an embed link back and follows the redirects until the player page shows up. the player ships its config as a scrambled blob (rot13, base64, a character shift, a reversal, base64 again) which plundr unscrambles to find the stream address.

the stream goes to yt-dlp. progress is parsed from a custom progress template and written to a log file. every download is its own transient systemd unit started with systemd-run, so the menu stays free and one failing job cannot touch another.

the interface is plain ANSI escape codes on the alternate screen. the skull, the crossed bones and the lettering are rendered from small height maps with a light source in the upper left and drawn with half block characters, two pixels per cell.

## the part you should read first

downloading from streaming sites can break their terms of service, and depending on the content and on where you live it can break copyright law. plundr is meant for videos you have the right to keep. what you point it at is your decision and your responsibility.

it also works by imitating a browser against pages that were never meant to be scripted. those pages change without notice, so expect it to break every now and then. the unscrambling step in particular is a moving target.

## run it

you need python 3.11 or newer, ffmpeg, yt-dlp, less and a terminal of at least 88 columns by 26 rows for the full logo. smaller terminals get a compact header and numbered menus, and say so. truecolor looks best, 256 colours works too.

```
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
./install.sh
plundr
```

the shebang of movie.py points at the venv python, so adjust it if your checkout does not live in /root/voedl.

keys in the menus: arrows or j and k to move, enter to select, a digit from 1 to 9 to jump to an entry, esc to go back, esc or ctrl+c on the main menu to leave. long lists scroll. any key skips the intro animation. a log opens in less, so q closes it again.

## dry run

type movie.test instead of a link and plundr pretends to be a site: two hosters, two audio tracks and an eight second test clip made by ffmpeg. the clip goes to a test folder next to your library, never into it. use it to check the whole chain from the menu to the copy.

## configure

the paths live at the top of movie.py.

* LOCAL_DIR is where downloads land first
* HDD_MOUNT is a mount point that has to be mounted before anything is written below it
* REMOTE_HOST is the machine that runs the media server
* REMOTE_DIR is the movie folder on that machine
* REMOTE_TEST_DIR is the folder used by the dry run
* LOG_DIR holds one log per job

set NO_COLOR=1 for plain text and MOVIE_NOANIM=1 to skip the animations. TERM=dumb gets plain text too. when the terminal is closed or killed, plundr puts it back the way it found it.

## tests

```
python3 -m unittest discover -s tests
```

the tests cover payload decoding, redirect handling, page parsing, the dry run download and the renderers.

## credits and license

the heavy lifting is done by yt-dlp and ffmpeg. MIT, see LICENSE.
