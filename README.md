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
