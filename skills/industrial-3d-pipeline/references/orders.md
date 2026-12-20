# 建单、交付和回读

命令在本技能目录执行。Python 3.9+，Blender 4.5.3 LTS 实测。BLENDER 指向可执行文件或 BPY_PYTHON 指向带 bpy 的 Python。已有 BLEND 请先在副本打包资源，并保证生成式依赖和必要缓存按项目约定可复建。脚本以禁用自动执行方式打开文件。受信任的自定义插件仍需单独验证。

## 用现有工程建单

```sh
P=scripts/pipeline.py
J="$HOME/3d-jobs/ORDER-01"
python3 "$P" order "$J" --id ORDER-01 --source "$HOME/packed.blend" \
    --industry 产品 --purpose 一款产品旋转展示 --formats mp4 png glb \
    --collection Product --frames 1 96 --still 48 --preset preview --device CPU
python3 "$P" audit "$J"
python3 "$P" plan "$J"
python3 "$P" pilot "$J"
python3 "$P" report "$J"
# 审看样帧并确认资源后再开始批量渲染
python3 "$P" run "$J" --workers 1 --chunk 8
python3 "$P" status "$J"
python3 "$P" pack "$J"
python3 "$P" verify "$J/delivery/ORDER-01-r1/ORDER-01-r1.zip"
python3 "$P" journal "$J" --change "按确认的机位制作第一版" --pending "客户终端和播放效果待核" --rollback "首版，保留原始工程"
```

order 和 showcase 需要新的目录。order 默认只排 MP4 预览。--formats 可多选，明确约定才加 blend。--revision 指定订单修订，--pool 指定任务池。画幅用 --size 宽 高，以像素为单位，MP4 要偶数宽高。--frames 限定渲染帧范围，--still 选海报帧；GLB 动画用源文件完整时间轴。运动和海报并存时，海报默认用 trial。小样用 --preset test，面向客户的画质另做试片。已有项目不要反复初始化覆盖，改版用新目录和修订号。

## 原创样件

```sh
python3 scripts/pipeline.py showcase ~/drive-preview --id DRIVE --device CPU --size 960 540
python3 scripts/pipeline.py audit ~/drive-preview
python3 scripts/pipeline.py pilot ~/drive-preview
# 确认试片后 run，再 pack。此示例专门包含了可编辑母版
```

拆解演示使用 Product 集合，1–96 帧，24 fps。第 48 帧为分解状态。展示几何不承担齿轮啮合或加工设计。需要真实光照的动画用 trial；默认预览运动镜头是 Workbench。可用命令行 Blender 生成独立的打印小件，或直接用安装了 bpy 的 Python 执行 keepsake.py。

```sh
blender -b --factory-startup --disable-autoexec --python-exit-code 1 -P scripts/keepsake.py -- "$HOME/keepsake.blend"
python3 scripts/pipeline.py order ~/tag-order --id TAG --source ~/keepsake.blend --collection Print \
  --formats png stl glb blend obj fbx --geometry-only --size 1200 800 --preset trial
python3 scripts/pipeline.py audit ~/tag-order
python3 scripts/pipeline.py pilot ~/tag-order
python3 scripts/pipeline.py pack ~/tag-order
```

## 可按纸卡尺寸重建的相框

同款不同尺寸可按以下参数重新生成。--card 为纸卡实测宽、高，--gap 为每边设计余量，单位为毫米。每边限 35–200 mm，单边余量限 0.2–1 mm。这个范围用于建模，具体材料与打印精度需另测。也可用带 bpy 的 Python 直接运行脚本。

```sh
blender -b --factory-startup --disable-autoexec --python-exit-code 1 -P scripts/photo_frame.py -- "$HOME/card.blend" --card 63 88 --gap 0.3
python3 scripts/pipeline.py order ~/card-job --id CARD --source ~/card.blend --collection Print --formats png stl glb --size 1620 1080 --preset trial
python3 scripts/pipeline.py audit ~/card-job
python3 scripts/pipeline.py pilot ~/card-job
python3 scripts/pipeline.py pack ~/card-job
python3 scripts/stl_probe.py ~/card-job/delivery/CARD-r1/files/model.stl --output ~/card-job/reports/card.json
```

Print 只放框体，Studio 放纸卡、背面展示副本和灯光。基准样件单壳 81 × 106 × 4.8 mm，正面最窄净窗 59 × 84 mm，背槽平直段 63.6 × 88.6 mm，槽深 2.4 mm。从截面数据取相对高度 20%、40% 的内环边界核对窗口，60%、80% 核背槽。前后倒角会改变端面尺寸。需另配背纸或胶带固定，未含支架、卡扣和实物试印。逐单先核厚度、倒角遮挡、补偿和背部固定方式。

## 二进制 STL 的几何抽查

交付前可用纯 Python 对不超过 20 万个三角面的单件做独立抽查。一般文件运行前两行。第三行只针对配套的原版车迷吊牌，按样件位置估算挂孔和底板。检查只读取 STL，输出的 JSON 名称不得与已有文件重复。

```sh
python3 scripts/stl_probe.py --self-test
python3 scripts/stl_probe.py ~/tag-order/delivery/TAG-r1/files/model.stl --output ~/tag-order/reports/check.json
python3 scripts/stl_probe.py ~/tag-order/delivery/TAG-r1/files/model.stl --roadster --output ~/tag-order/reports/hole.json
```

报告含尺寸、连通性、体积、最低面共面面积、相交候选和六个水平截面。坐标单位按原 STL 数值保留。退出码 0 代表抽查未触发警示，1 需人工复核，2 表示检查未完成或方法自测失败。排除共享顶点的三角面对可能遗漏局部交叠，抽样截面也不能代表整件壁厚。进入实物制作前另做切片、设备配合与试印。

## 导出边界

|成果|自动动作|仍需人工或专业验证|
|---|---|---|
|PNG|单帧核尺寸，Cycles EXR 用 Blender 按 AgX 输出显示图|透明通道、色彩与构图|
|MP4|连续帧编码，ffprobe 核帧数、平均帧率、时长、画幅、音轨，再解码|镜头内容、音画同步、合同编码规格|
|EXR|按镜头和帧号原样交付半精度序列|色彩工作空间、通道和后期需求|
|GLB|按指定集合导出，校文件头和外链，合并场景动作，导入空场景核网格、动作、首帧世界坐标和三轴尺寸|目标播放器、尺寸、材质、骨架、约束烘焙和动画语义|
|OBJ、FBX|必须确认 --geometry-only。仅独立无动画网格，应用变换和修改器，核对象数、首帧边界、三角面数和有 UV 的网格数量|无材质、贴图、层级、约束或骨架。OBJ 坐标以米计，Y 向上。FBX 在 Blender 回读为公制，目标软件坐标和单位另验|
|STL|独立单壳静态网格，按毫米烘焙变换和修改器，重导核尺寸、连通性、流形、法向和正体积|自交、壁厚、公差、支撑、切片、材料和实机打印|
|BLEND|明确要求时另存副本，清理文件浏览器路径和渲染戳，重开核对象、时间轴及依赖|源文件包含隐藏对象、文本、元数据和素材。必须在副本脱敏、核对使用权和客户可编辑范围|

[glTF 2.0 单位为米](https://registry.khronos.org/glTF/specs/2.0/glTF-2.0.html#coordinate-system-and-units)。GLB 回读在首帧比对模型的世界坐标边界。若导出器只遗漏了场景单位换算，在根节点上方补一次等比变换，再重新回读。比例或位置仍不符就停止出包。未设置单位的场景按 1 单位等于 1 米处理，尺寸关键时先核源文件。动画中间帧的变形与动作仍须人工复核。

纯模型订单没有渲染任务，直接 audit、plan、pack。纯模型的 status 不代表已验收。GLB、STL、OBJ、FBX 需明确集合。纯几何选项只影响 OBJ/FBX。STL 本身不保存单位标签和材质，交付说明写毫米。多个静态网格、角色动画、压缩或不同打印件按实际目标拆单。客户要求其他格式时，保留在 routing.csv，接入目标软件验证前 pack 会中止。

音轨用 --audio 给出独立源文件，短音频尾端补静音，过长按视频时长截取。需要片头偏移先做好对齐版本。MP4 需 FFmpeg 与 ffprobe，支持环境变量 FFMPEG、FFPROBE，优先 libx264，无此编码器时回退 MPEG-4 Part 2。若明确要求 H.264，须先验证编码器并以清单实测 codec 为准。

## 手工多镜头与回退

init 只提供运行骨架和四帧示例任务。替换 jobs.json 后，若要自动打包还需明确编写 order.json，例如下列海报和影片分别引用两个镜头。order 的 model 指向用于导出和回读的独立母版。status 针对当前任务表，pack 只要求本次交付所引用的渲染镜头完整。多工程、带外链或专业原生文件按行业矩阵另行复核。

```json
{
  "id":"P01", "revision":"2", "industry":"文创", "purpose":"线上展示",
  "model":"source/model.blend", "collection":"Product",
  "deliver":[{"format":"mp4","job":"motion"},{"format":"png","job":"poster"},{"format":"glb"}]
}
```

每版归档在 delivery/订单号-r修订/，含可浏览的 files 和 ZIP。内含 manifest.json、文件字节数、SHA-256 和回读摘要。verify 校对清单、路径、文件内容摘要、检查项及部分文件头。v2 还用 ZIP 注释核清单哈希。校验防止误传或缺损，不验证发布人身份或客户验收。保留 reports/events 的机器记录，并在项目 CHANGELOG.md 记录业务决定。失败后查看 reports 的日志，修复后同版本未出包的任务可继续，已成功的交付不覆盖。

### 给每次交付留证据

pack 成功后自动写入 reports/events。主控执行 journal 时须用真实的变更说明、未测范围和回退办法。工具核对 ZIP、已展开的文件、清单和本机出包事件，按本地时区记录出包日期以及校验和前缀，完整值见事件链接。默认登记当前修订号。补录旧版可指定 --revision，按从旧到新的顺序执行。相同条目再次运行无额外记录，同版不同内容会停止。表头被定制时保留原日志，按项目约定手工补记。不要从多台节点同时修改同一份业务日志。

在 routing.csv 中按实际复验结果更新状态及证据链接，保留输入版本。脚本不把机器回读当成客户验收。没有出包的试验和回退应手工补记原因、影响和原件位置。

## 原创书房演示

用 studio.py 生成一帧公制室内小景，适用于软装和陈列表现。Room 为主体集合，环境、灯光与相机分开。木纹和织物采用 Blender 程序材质，其他格式需另做烘焙和回读。此样件不用于实测或施工。

```sh
blender -b --factory-startup --disable-autoexec --python-exit-code 1 -P scripts/studio.py -- "$HOME/studio.blend"
python3 scripts/pipeline.py order ~/room-order --id ROOM --source ~/studio.blend --collection Room --formats png blend --size 1800 1200 --preset trial
python3 scripts/pipeline.py audit ~/room-order
python3 scripts/pipeline.py run ~/room-order
python3 scripts/pipeline.py pack ~/room-order
```

## 交付前的元数据

渲染关闭文件名与机器等戳记。FBX 从隔离的未保存场景导出，避免写入母版路径。源文件交付时另存 UI 文件浏览器路径已清理的 BLEND，原始输入不改动。对任意客户工程，这些步骤不能覆盖隐藏物体、场景文字、预览、脚本、打包图片路径及素材许可。先在独立副本中人工核对，再允许分发给节点或客户。要求逐字节一致的原件交接需单独核对原件授权与哈希。
