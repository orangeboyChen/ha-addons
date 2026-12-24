# Music Assistant

[English](README.md)

[加载项镜像](https://github.com/orangeboyChen/ha-addons/tree/main/music_assistant/Dockerfile)基于官方 MA 稳定版，每次启动拉取 [QQ音乐 · 音乐搭子](https://github.com/orangeboyChen/ma-qqmusic-musicbuddy)。支持 amd64、aarch64，沿用 MA 官方 Ingress 入口。

## 切换步骤

如果你已经安装了旧版搭子加载项，改名后 HA 会把它识别为独立的新加载项。原有配置和曲库仍在旧实例的数据目录中。

1. 备份原来的 Music Assistant，关闭它的开机启动并停止服务。两者使用相同的宿主机端口。新加载项有独立的私有数据目录，首次启动需重新配置音源和曲库。
2. 按[插件中文文档](https://github.com/orangeboyChen/ma-qqmusic-musicbuddy/blob/main/README.zh-CN.md) 准备有权使用的原版页面资源，将 `musicbuddy-view.zip` 上传到 HA 的 media 共享目录根部。启动时会在 /data 缺包时复制一份，由插件校验文件。资源包保留在你的设备上。
3. 启动加载项，打开 Web UI，在 MA 里登录 QQ 音乐，到「设置 → 插件」添加音乐搭子。选好播放器后开启搭子。网页控制台通过 MA 原生插件页面打开。
4. 切回时，先停这个加载项，再启动原版。避免两个服务同时占用相同的端口或数据目录。

## 配置

| 选项 | 默认值 | 用法 |
| --- | --- | --- |
| `musicbuddy_ref` | `main` | 每次启动拉取插件主分支。也可以填完整 40 位小写提交 SHA 锁定版本，填 `off` 关闭。 |
| `safe_mode` | `false` | 跳过插件下载，以 MA 安全模式启动。 |
| `log_level` | `info` | MA 日志等级。 |

默认设置会以 MA 的权限运行插件主分支代码，使用 MA 的开发插件加载机制。网络不可用时，优先尝试 /data 里同一引用上次通过校验的缓存。首次下载失败时，MA 仍会单独启动，重启可重试。若更新后插件异常，可以固定到已知可用的提交，或设为 `off`。MA 社区目录沿用官方配置。

## 镜像构建

[Build Music Assistant](https://github.com/orangeboyChen/ha-addons/actions/workflows/music-assistant.yml) 在 PR 中分别用 amd64 和 arm64 原生运行器构建并启动 MA。镜像相关改动合入 main 后，两项检查通过才会发布到 GHCR。需要单独重建 MA 时，打开该工作流，选择「Run workflow → main」。[定时更新任务](https://github.com/orangeboyChen/ha-addons/actions/workflows/update-ddns-go.yml) 每 30 分钟检查一次上游正式版。

## 本地验证

发布到 `ghcr.io/orangeboychen/ha-addons-music_assistant`。在本目录执行以下命令。启动测试会下载插件并运行临时 MA 实例，退出时清理测试容器。

```sh
python3 -m unittest discover -s tests
tag=$(ruby -ryaml -e 'puts YAML.load_file("config.yaml").fetch("version")')
docker build --build-arg UPSTREAM_IMAGE_TAG="$tag" --build-arg UPSTREAM_RELEASE_TAG="$tag" -t buddy:smoke .
bash tests/smoke.sh buddy:smoke
```
