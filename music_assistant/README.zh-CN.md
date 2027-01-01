# Music Assistant

[English](README.md)

[加载项镜像](https://github.com/orangeboyChen/ha-addons/tree/main/music_assistant/Dockerfile)基于官方 MA 稳定版，每次启动拉取 [QQ音乐 · 音乐搭子](https://github.com/orangeboyChen/ma-qqmusic-musicbuddy)。支持 amd64、aarch64，沿用 MA 官方 Ingress 入口。

## 切换步骤

如果你已经安装了旧版搭子加载项，改名后 HA 会把它识别为独立的新加载项。原有配置和曲库仍在旧实例的数据目录中。

1. 备份原来的 Music Assistant，关闭它的开机启动并停止服务。两者使用相同的宿主机端口。新加载项有独立的私有数据目录，首次启动需重新配置音源和曲库。
2. 启动时会根据插件的 SHA-256 清单校验本地界面。首次启动、缺包、文件损坏或版本变更时，加载项会自动从 QQ 下载并校验所需的网页脚本和样式。请确保你有权使用这些资源。离线环境也可以提前把校验过的 `musicbuddy-view.zip` 放进 HA 的 media 共享目录。
3. 启动加载项，打开 Web UI，在 MA 里登录 QQ 音乐，到「设置 → 插件」添加音乐搭子。选好播放器后开启搭子。侧栏的「QQ音乐 · 音乐搭子」会像 Party 一样在 MA 内打开，保留 MA 导航和播放器，不依赖浏览器弹窗。此功能需要本 PR 构建的新镜像；只更新 `musicbuddy_ref` 不会改变旧镜像的侧栏行为。
4. 切回时，先停这个加载项，再启动原版。避免两个服务同时占用相同的端口或数据目录。

资源保存在 `/data/musicbuddy-view.zip`。启动时先校验缓存，再检查可选的 `/media/musicbuddy-view.zip` 离线包，最后才访问 QQ。下载限时 35 秒。超时或文件校验失败会保留旧包，MA 照常启动，下次重启重试。网页返回 HTTP 503 时，在加载项日志里查找 `[MusicBuddy]`。插件打开页面时还会再次校验。

## 配置

| 选项 | 默认值 | 用法 |
| --- | --- | --- |
| `musicbuddy_ref` | `main` | 每次启动拉取插件主分支。也可以填完整 40 位小写提交 SHA 锁定版本，填 `off` 关闭。 |
| `safe_mode` | `false` | 跳过插件下载，以 MA 安全模式启动。 |
| `log_level` | `info` | MA 日志等级。 |

默认设置会以 MA 的权限运行插件主分支代码，使用 MA 的开发插件加载机制。网络不可用时，优先尝试 /data 里同一引用上次通过校验的缓存。首次下载失败时，MA 仍会单独启动，重启可重试。若更新后插件异常，可以固定到已知可用的提交，或设为 `off`。MA 社区目录沿用官方配置。

## 镜像构建

打开 [Update add-ons](https://github.com/orangeboyChen/ha-addons/actions/workflows/update-addons.yml)，选中 `main` 并点击「Run workflow」，填写 `addon=music_assistant` 并勾选 `force_build` 即可单独重建 MA；留空则检查全部已注册的插件。同一个工作流每 30 分钟检查一次上游正式版，在 amd64 和 arm64 原生运行器上启动待发布的镜像，确认搭子功能通过验证后才推送到 GHCR。相关 PR 会构建并执行 smoke test，但不会发布镜像；推送普通分支也不会触发发布。测试始终验证真实注册、桥接、隔离的离线渲染和篡改拒绝；CDN 可达时还必须验证原版页面的哈希与渲染。若明确为外部网络连接故障，会报告在线未验证，但离线包装检查仍必须通过。可手动运行 [Check add-on updates](https://github.com/orangeboyChen/ha-addons/actions/workflows/check-addon-updates.yml) 并勾选 `strict_live_view`，强制验证线上 CDN 而不发布。

## 本地验证

发布到 `ghcr.io/orangeboychen/ha-addons-music_assistant`。在本目录执行以下命令。启动测试会下载插件并运行临时 MA 实例，退出时清理测试容器。

```sh
python3 -m unittest discover -s tests
tag=$(ruby -ryaml -e 'puts YAML.load_file("config.yaml").fetch("version")')
docker build --build-arg UPSTREAM_IMAGE_TAG="$tag" --build-arg UPSTREAM_RELEASE_TAG="$tag" -t buddy:smoke .
bash tests/smoke.sh buddy:smoke
```

镜像构建会读取官方镜像安装的前端版本，从相同版本的官方前端源码应用搭子路由补丁，运行菜单测试并构建。外层是本地可信桥接页，可申请 HTTPS 定位权限；内层 QQ 原版界面仍处于隔离沙箱。远程连接和 Ingress 仍使用 MA 默认插件入口。插件启动更新后会同步桥接静态资源，避免镜像中的旧脚本与新插件不一致。
