# Music Assistant

[简体中文](README.zh-CN.md)

This personal app uses [the Music Assistant image](https://github.com/orangeboyChen/ha-addons/tree/main/music_assistant/Dockerfile), based on the official stable MA server with the [QQ MusicBuddy plugin](https://github.com/orangeboyChen/ma-qqmusic-musicbuddy) fetched at startup. It supports amd64 and aarch64 and uses the standard MA Ingress interface.

## Before switching

If you installed the previous MusicBuddy app, the new slug gives this app separate storage. Your existing settings and library stay with the previous app.

1. Back up the original Music Assistant app. Stop it and turn off its automatic startup before starting this one. Both use the same host ports. Each app has its own private data directory. This app starts with separate settings and a new library.
2. Start the app. After fetching the plugin the launcher checks its local UI against the plugin’s SHA-256 manifest. On first use or a version change it fetches the required public JS and CSS directly from QQ. Use only resources you are authorized to use. Offline installs can put a verified `musicbuddy-view.zip` in the Home Assistant media share before startup.
3. Start this app and open its Web UI. Set up QQ Music in Music Assistant and add MusicBuddy under Settings → Plugins. Select a player, then enable MusicBuddy. The web console uses the stock MA provider page.
4. To switch back, stop this app and restart the official one. Avoid simultaneous use of the same storage and ports.

The archive lives at `/data/musicbuddy-view.zip`. A valid cache takes priority over the optional `/media/musicbuddy-view.zip` import. Downloads have a 35-second deadline. If the CDN is unavailable or a hash changes, the previous archive stays intact. MA starts and the launcher retries on restart. Check the app log for `[MusicBuddy]` if the web view returns HTTP 503. The plugin verifies the assets again when opening the page.

## Options

| Key | Default | Behavior |
| --- | --- | --- |
| `musicbuddy_ref` | `main` | Follow the plugin's main branch, pin a full lowercase 40-character commit SHA, or use `off` to skip it. |
| `safe_mode` | `false` | Skip the download and start MA in safe mode. |
| `log_level` | `info` | MA server log level. |

The default tracks external code with MA permissions on each restart. The plugin uses MA's development provider loader. If GitHub is unavailable, the launcher tries a validated copy of the same ref in /data. On first boot without a download, MA starts without MusicBuddy. Restart to retry. If an update breaks the plugin, select a known working commit or `off`. The normal MA community catalog is unchanged.

## Image builds

Open [Update add-ons](https://github.com/orangeboyChen/ha-addons/actions/workflows/update-addons.yml) and choose **Run workflow → main** with `addon=music_assistant` and `force_build=true` to rebuild Music Assistant only. Leave the add-on empty to check both registered add-ons. The same action checks upstream releases every 30 minutes, booting selected amd64 and arm64 images on native runners and verifying MusicBuddy before publishing. Relevant pull requests build and smoke-test images without publishing them; branch pushes do not publish. The smoke test always checks the real registration, bridge, isolated offline rendering and integrity rejection. The original CDN UI must also render when reachable; a confirmed CDN transport outage is reported as online-unverified instead of failing the offline packaging check. Run [Check add-on updates](https://github.com/orangeboyChen/ha-addons/actions/workflows/check-addon-updates.yml) manually with `strict_live_view=true` to require live CDN validation without publishing.

## Local verification

The workflow publishes `ghcr.io/orangeboychen/ha-addons-music_assistant`. Run these checks from this folder. The smoke test downloads the plugin and starts a temporary MA server, then removes its container.

```sh
python3 -m unittest discover -s tests
tag=$(ruby -ryaml -e 'puts YAML.load_file("config.yaml").fetch("version")')
docker build --build-arg UPSTREAM_IMAGE_TAG="$tag" --build-arg UPSTREAM_RELEASE_TAG="$tag" -t buddy:smoke .
bash tests/smoke.sh buddy:smoke
```

The image builds the frontend release installed by the selected official MA image, applies the MusicBuddy route patch, and checks the navigation tests before building. On a same-origin direct connection, MusicBuddy opens inside MA like Party, preserving navigation and the player without a popup. The trusted local bridge can request HTTPS location permission; the original QQ view remains sandboxed. Remote and Ingress sessions retain the standard provider-page entry. This requires a rebuilt image; changing only `musicbuddy_ref` cannot change an old frontend. Startup refreshes the local bridge assets to match the downloaded provider.
