# Linking Spotify

1. Go to [developer.spotify.com/dashboard](https://developer.spotify.com/dashboard)
2. Create an app, tick **Web API**, and set the redirect URI to `http://127.0.0.1:8888/callback` (Spotify no longer accepts `localhost`)
3. Copy the Client ID and Client Secret
4. Click **Connect** on the Spotify card in Dacx desktop and paste them in

Controlling playback through the Spotify Web API needs **Spotify Premium**.

The queue is read-only: Spotify's Web API cannot jump to a queued song.

[Back to the front page](../README.md)
