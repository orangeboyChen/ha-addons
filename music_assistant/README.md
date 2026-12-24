# Music Assistant

[简体中文](README.zh-CN.md)

This personal app uses [the Music Assistant image](https://github.com/orangeboyChen/ha-addons/tree/main/music_assistant/Dockerfile), based on the official stable MA server with the [QQ MusicBuddy plugin](https://github.com/orangeboyChen/ma-qqmusic-musicbuddy) fetched at startup. It supports amd64 and aarch64 and uses the standard MA Ingress interface.

## Before switching

If you installed the previous MusicBuddy app, the new slug gives this app separate storage. Your existing settings and library stay with the previous app.

1. Back up the original Music Assistant app. Stop it and turn off its automatic startup before starting this one. Both use the same host ports. Each app has its own private data directory. This app starts with separate settings and a new library.
2. Follow the [plugin guide](https://github.com/orangeboyChen/ma-qqmusic-musicbuddy#readme) to prepare an authorized local copy of the original UI. Upload `musicbuddy-view.zip` to the root of the Home Assistant media share. The first start copies it into /data if absent. The plugin verifies the bundled assets. The QQ files remain on your server.
3. Start this app and open its Web UI. Set up QQ Music in Music Assistant and add MusicBuddy under Settings → Plugins. Select a player, then enable MusicBuddy. The web console uses the stock MA provider page.
4. To switch back, stop this app and restart the official one. Avoid simultaneous use of the same storage and ports.

## Options

| Key | Default | Behavior |
| --- | --- | --- |
| `musicbuddy_ref` | `main` | Follow the plugin's main branch, pin a full lowercase 40-character commit SHA, or use `off` to skip it. |
| `safe_mode` | `false` | Skip the download and start MA in safe mode. |
| `log_level` | `info` | MA server log level. |

The default tracks external code with MA permissions on each restart. The plugin uses MA's development provider loader. If GitHub is unavailable, the launcher tries a validated copy of the same ref in /data. On first boot without a download, MA starts without MusicBuddy. Restart to retry. If an update breaks the plugin, select a known working commit or `off`. The normal MA community catalog is unchanged.

## Image builds

Open [Build Music Assistant](https://github.com/orangeboyChen/ha-addons/actions/workflows/music-assistant.yml) and choose **Run workflow → main** to rebuild Music Assistant only. The [scheduled updater](https://github.com/orangeboyChen/ha-addons/actions/workflows/update-ddns-go.yml) checks upstream releases every 30 minutes. Both paths boot the selected amd64 and arm64 images on native runners and verify MusicBuddy before pushing those images to GHCR. Pull requests and branch pushes do not trigger builds.

## Local verification

The workflow publishes `ghcr.io/orangeboychen/ha-addons-music_assistant`. Run these checks from this folder. The smoke test downloads the plugin and starts a temporary MA server, then removes its container.

```sh
python3 -m unittest discover -s tests
tag=$(ruby -ryaml -e 'puts YAML.load_file("config.yaml").fetch("version")')
docker build --build-arg UPSTREAM_IMAGE_TAG="$tag" --build-arg UPSTREAM_RELEASE_TAG="$tag" -t buddy:smoke .
bash tests/smoke.sh buddy:smoke
```
