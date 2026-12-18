# my-epg

Russ's custom IPTV guide.

**Guide link for every TV:**
`https://raw.githubusercontent.com/Ninjasunite/my-epg/epg/epg.xml.gz`

**Guide link to share with anyone on the same provider (no custom playlist needed):**
`https://raw.githubusercontent.com/Ninjasunite/my-epg/epg/epg-share.xml.gz`

**Setup page for friends on the same provider (their own login, your categories):**
`https://ninjasunite.github.io/my-epg/`

- `streams.json`: the provider's channel list (names and IDs only, no logins)
- `scripts/organize.py`: sorts channels into the custom groups with emojis
- `scripts/build_epg.py`: links channels to the iptv-epg.org guides and builds the guide
- `.github/workflows/build.yml`: rebuilds everything every 6 hours

Logins are only ever stored in GitHub Secrets, never in this repo.
