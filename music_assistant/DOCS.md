# Music Assistant

[English setup](https://github.com/orangeboyChen/ha-addons/blob/main/music_assistant/README.md) · [中文安装说明](https://github.com/orangeboyChen/ha-addons/blob/main/music_assistant/README.zh-CN.md)

Back up and stop the official MA app first. These apps share ports and have independent data. The launcher automatically downloads and verifies the QQ web UI on first start. A verified `/media/musicbuddy-view.zip` also works offline. Connect QQ Music and enable MusicBuddy in MA settings.

首次启动前请备份并停止官方 MA，两者端口相同、数据独立。启动器会自动下载并校验原版页面。离线时可提供 `/media/musicbuddy-view.zip`。启动后登录 QQ 音乐，在 MA 插件设置中启用搭子。

`musicbuddy_ref` accepts `main`, a full commit SHA, or `off`. 默认启动跟随搭子主分支，也可以固定提交或关闭。

The image includes the MusicBuddy in-app frontend route for same-origin direct connections. Rebuild the image to install this route; pinning a newer provider SHA only updates the provider and bridge assets.
