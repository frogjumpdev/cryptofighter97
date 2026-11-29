# 把 Mixamo 下载的 FBX 放在这里

这个文件夹里的 FBX **不会提交到 Git**（见仓库根目录的 `.gitignore`）：Mixamo 允许把角色和动作用在游戏里，但不允许公开原始文件。仓库里只放渲染好的像素图（`art/fighter/`）。

文件名不用改，保持 Mixamo 下载时的名字（比如 `Lead Jab (1).fbx`）。哪个游戏动作用哪个文件、取哪几帧，写在 `art_src/fbx_anims.json` 里。配置里写了但这里没有的文件，对应的动作会继续用程序生成的版本。

现在用到的文件：`Boxing`、`Short Step Forward`、`Step Backward (1)`、`Crouching Idle`、`Jump (1)`、`Center Block`、`Hit Reaction (1)`、`Big Stomach Hit`、`Knocked Down`、`Getting Up`、`Knocked Out`、`Lead Jab (1)`、`Jab Cross`、`Kicking (1)`、`Kicking (2)`、`Cross Punch`、`Roundhouse Kick (1)`、`Flying Kick`、`Illegal Elbow Punch`、`Jumping Up`、`Mma Kick`（都是 `.fbx`）。

至少要有一个文件是 **With Skin**（带角色模型），其余可以是 Without Skin。渲染方法见 `art_src/README.md`。
