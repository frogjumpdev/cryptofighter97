# 把 Mixamo 下载的 FBX 放在这里

这个文件夹里的 FBX **不会提交到 Git**（见仓库根目录的 `.gitignore`）：Mixamo 允许把角色和动作用在游戏里，但不允许公开原始文件。仓库里只放渲染好的像素图（`art/fighter/`）。

文件名按 `art_src/fbx_anims.json` 里写的来，例如：

| 文件名 | 游戏里的动作 |
|---|---|
| `idle.fbx` | 站立（格斗架势） |
| `st_lp.fbx` / `st_hp.fbx` | 站轻拳 / 站重拳 |
| `st_lk.fbx` / `st_hk.fbx` | 站轻脚 / 站重脚 |
| `hit.fbx` | 受击 |
| `down.fbx` / `getup.fbx` | 被打倒 / 起身 |
| `tatsu.fbx` | 旋风腿 |

完整列表见 `fbx_anims.json`。少了的文件没关系，那几个动作会继续用程序生成的版本。

至少要有一个文件是 **With Skin**（带角色模型），其余可以是 Without Skin。渲染方法见 `art_src/README.md`。
