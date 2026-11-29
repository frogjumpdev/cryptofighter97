# 3D 转像素：角色精灵图的生成流程

游戏里的角色图（`art/fighter/`）全部由这里的脚本用 Blender 渲染出来，不是手画的。改姿势、改配色、改招式帧数后，重新跑一遍即可（约 10 秒）。

![精灵图预览](../docs/sprites.png)

## 运行

1. 下载 [Blender 4.5 LTS](https://www.blender.org/download/lts/)（免安装版即可；4.2 以后的版本应该都能用）。
2. 在仓库根目录运行：

```bash
blender -b --factory-startup -P art_src/render_fighter.py
```

输出到 `art/fighter/`：`fighter_p1.png`、`fighter_p2.png`（两套配色）和 `fighter.json`（Aseprite 的 json-array 格式）。

只想看某几个动画时（调姿势很方便），输出到别的目录：

```bash
blender -b --factory-startup -P art_src/render_fighter.py -- --out /tmp/preview --only st_hp,dp
```

## 文件

| 文件 | 内容 |
|---|---|
| `character.py` | 角色设计：骨骼长度、每个身体部件的形状和粗细、材质、P1/P2 配色、光照方向、画布大小 |
| `rig.py` | 骨骼求解：姿势 → 每个部件的位置和朝向。手脚用两节骨骼 IK，只需要写拳头和脚踝的位置 |
| `anims.py` | 所有动画和关键姿势。招式的节奏直接读 `data/greybox_fighter.json` |
| `render_fighter.py` | 在 Blender 里搭模型、逐张渲染、描边、套调色板、打包精灵图 |
| `render_fbx.py` | 读取 Mixamo 等 FBX 角色和动作来渲染（没提供的动作用程序版补上） |
| `fbx_anims.json` | FBX 渲染的配置：每个游戏动画用哪个文件、取哪几帧 |
| `pixelize.py` | 两种渲染共用的部分：相机、卡通材质、描边、调色板、打包 |

## 原理

1. **搭模型**：用圆柱、椭球、楔形拼出角色，每个部件是一个物体。
2. **摆姿势**：`rig.py` 算出每个部件的位置，直接设置到物体上（不用 Blender 的骨骼和关键帧，所以不受 Blender 版本变化影响）。
3. **渲染**：正交相机从侧面看，1 个单位 = 1 像素，160×136 画布。渲染器关掉抗锯齿（每个像素只采样中心），所以边缘是干净的像素锯齿。
4. **卡通着色**：材质按“表面朝向光源的程度”只输出亮 / 中 / 暗三种固定颜色，没有渐变，天然就是像素画的分色。
5. **描边**：
   - 外轮廓：贴着透明区域的像素画成深色描边；
   - 内描线：再渲染一张“部位编号图”（身体、近侧手臂、远侧手臂、近侧腿、远侧腿各一种颜色），两个部位交界处，在离镜头较远的那一侧画一条暗线。这样手臂挡在身体前面时也分得清。
6. **调色板**：所有像素对齐到调色板。P2 配色是按调色板索引换色得到的，所以两套图像素一一对应。

## 改姿势

姿势里只写关键点，单位是像素，原点在脚底中心，x 向前、z 向上（和游戏里的判定框同一个坐标系）：

```python
HP_S = P(STANCE, pelvis=(6, 36), lean=17, chest_yaw=12,
         fist_n=(46, 57, -2),   # 近侧拳头打到 x=46、离地 57 像素的位置
         foot_n=(-10, 3, 25))   # 近侧脚踝，最后一个数是脚尖上翘角度
```

- `_n` = 靠近镜头的一侧（后手、后脚），`_f` = 远的一侧（前手、前脚）
- 拳脚够不着目标时会自动把手脚拉长，最多 1.35 倍（动画里常用的夸张手法）
- 想让攻击和判定对上：把拳头 / 脚的位置摆在 JSON 里对应 hitbox 的范围内，游戏里按 1 显示判定框检查

动画的节奏用相对招式帧数的写法：

```python
ANIMS["st_hp"] = timed("st_hp", [
    (1, HP_W1),            # 第 1 帧：蓄力
    ("S-1", ...),          # 判定出现的前一帧
    ("S", HP_S),           # 判定出现的那一帧：打到最远
    ("A+1", ...),          # 硬直开始
    ("E-6", ...),          # 结束前 6 帧
])
```

所以在 JSON 里改了发生 / 持续 / 硬直以后，**重新渲染一次**，动画会自动对齐。没重新渲染时游戏照样能玩，`tests/run_tests.gd` 会提示哪些招式的动画和帧数对不上。

## 改配色 / 加配色

`character.py` 里的 `PALETTES`：每种材质 4 个颜色（亮、中、暗、内描线）。加一套配色（比如 `"p3"`）会自动多输出一张 `fighter_p3.png`。

## 用 Mixamo（或其他 FBX 骨骼动画）

`render_fbx.py` 读取 FBX 角色和动作，用同样的方法（正交相机、无抗锯齿、三档卡通着色、描边、调色板）渲染成游戏用的精灵图。

### 1. 下载

在 Mixamo 选好一个角色，所有动作都用这个角色下载：

- Format：`FBX Binary (.fbx)`；Frames per Second：`30`；Keyframe Reduction：`none`
- 第一个动作选 **With Skin**（带模型），其余选 **Without Skin**
- 会移动的动作（走、跳）勾上 **In Place**

### 2. 放文件

把 FBX 放进 `art_src/mixamo/`，文件名不用改，直接在 `art_src/fbx_anims.json` 里写 Mixamo 下载时的名字（比如 `"Lead Jab (1).fbx"`）。**这个文件夹里的 FBX 不会提交到 Git**（Mixamo 不允许公开原始文件）。

### 3. 渲染

```bash
blender -b --factory-startup -P art_src/render_fbx.py
```

输出同样是 `art/fighter/`。配置里写了、但文件还不存在的动画，会自动用程序生成的版本补上，所以可以几个几个地加。只想看效果、先不覆盖游戏里的图：

```bash
blender -b --factory-startup -P art_src/render_fbx.py -- --out /tmp/preview --only idle,st_hp
```

脚本会自动：把角色转成面朝右、脚底贴地、按 `height_px` 缩放到 78 像素高；把材质换成三档卡通色（保留原来的颜色或贴图）；按骨骼区分身体 / 前后手 / 前后脚来画内描线；把所有原画的颜色聚类成一套调色板；P2 = 有颜色的部分（皮肤除外）转 `p2_hue_shift` 度色相。

### 4. 配置写法（`fbx_anims.json`）

| 写法 | 用途 | 例子 |
|---|---|---|
| `"drawings": N, "duration": 帧数` | 循环动画：均匀取 N 张 | 站立、走路 |
| `"at": [0.25, 0.6], "durations": [7, 7]` | 按比例取几张（0 = 开头，1 = 结尾） | 受击、跳跃 |
| `"frame": "last"` | 取一张（`first` / `middle` / `last` / 具体帧号） | 蹲、倒地 |
| `"peak": "auto"` | **招式**：按 `data/greybox_fighter.json` 的帧数排节奏，判定出现的那一帧用拳脚伸得最远的那一帧 | 所有攻击 |
| `"peak": 14` | 自动找得不对时，手动指定“打到最远”是源动画的第几帧 | |
| `"range": [5, 40]` | 只用源动画的这一段（去掉前后多余的部分） | |
| `"sequence": [ ... ]` | 几段拼起来，每段可以来自不同文件 | 倒地 30 帧 + 起身 |
| `"reverse": true` | 倒着放 | 拿前进动作当后退 |
| `"lock": true` | 去掉动作自带的水平位移，原地播放（游戏里的移动由代码控制） | 前冲的拳、走路、被打飞 |
| `"lower": {"file": ..., "frame": ...}` | 上下半身拼接：骨盆和双腿用另一个动作的某一帧 | 蹲姿 + 刺拳 = 蹲轻拳；空中收腿 + 直拳 = 跳重拳 |
| `"peak_limb": "hands"` | 自动找最远帧时只看手（`feet` 只看脚，默认都看；用了 `lower` 时默认只看手） | |

整体设置：`height_px` 角色身高（像素）、`palette_size` 调色板颜色数、`p2_hue_shift` P2 色相旋转角度、`p2_keep_skin` P2 换色时是否保留肤色（整个身体都是一种颜色的人偶模型要设成 `false`，否则 P2 和 P1 一样）。

源动画的帧号可以在 Blender 里导入 FBX 后看时间轴，或者在 Mixamo 网页预览里估一下（30 帧 = 1 秒）。

### 5. 检查

游戏里按 1 显示判定框，看拳脚和红色攻击框是否重合。对不上时有两种改法：改 `"peak"`（换一帧）、或者改 `data/greybox_fighter.json` 里的判定框位置（让判定迁就美术）。

### 其他 FBX 来源

只要是带骨骼的 FBX、骨骼名字里有 `LeftHand` / `RightFoot` / `LeftToeBase` 这样的命名（Mixamo 标准），都能直接用。别的命名规则的骨骼需要改 `render_fbx.py` 里的 `group_of_bone` 和 `EFFECTORS`。渲染出来后也可以导入 Aseprite 再手工修几张关键帧。
