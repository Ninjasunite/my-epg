# my-epg

Russ's custom IPTV guide.

**Guide link for every TV:**
`https://raw.githubusercontent.com/Wrap-pay/my-epg/epg/epg.xml.gz`

- `streams.json`: the provider's channel list (names and IDs only, no logins)
- `scripts/organize.py`: sorts channels into the custom groups with emojis
- `scripts/build_epg.py`: links channels to the iptv-epg.org guides and builds the guide
- `.github/workflows/build.yml`: rebuilds everything every 6 hours

Logins are only ever stored in GitHub Secrets, never in this repo.
