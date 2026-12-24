# Music Assistant · MusicBuddy

[English setup](https://github.com/orangeboyChen/ha-addons/blob/main/qqmusic_musicbuddy/README.md) · [中文安装说明](https://github.com/orangeboyChen/ha-addons/blob/main/qqmusic_musicbuddy/README.zh-CN.md)

Back up and stop the official Music Assistant app before starting this one. They share ports and have separate data. Place the authorized `musicbuddy-view.zip` in the HA media share, connect QQ Music and enable MusicBuddy in MA settings.

首次启动前请备份并停止官方 MA，两者端口相同、数据独立。将已校验的 `musicbuddy-view.zip` 放到 HA 的 media 共享目录，再连接 QQ 音乐并在 MA 插件设置中启用搭子。

`musicbuddy_ref` accepts `main`, a full commit SHA, or `off`. 默认启动跟随搭子主分支，也可以固定提交或关闭。
