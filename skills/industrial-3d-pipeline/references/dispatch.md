# 任务分流

Python 3.9+。设置 BLENDER 指向桌面可执行文件，或 BPY_PYTHON 指向装有 bpy 的 Python。若无显式设置，先找 PATH、Mac 标准安装位置，再找 ~/.local/share/industrial-3d-pipeline/env/bin/python 和当前 Python。work 兼容原版单帧执行，run 默认每批 8 帧，先按 priority 从高到低排序，同优先级保留原顺序。默认 local。--node 指定节点名，--limit 1 只出一帧。项目初始化不会覆盖已有模板。status 复算校验和，未完退出非零。jobs.json 是数组，每项有唯一 id、相对 file、preset、start、end、revision、pool、device，选填 size 数组和整数 fps。test 为 160×90 Cycles CPU 小样，preview 为 Workbench PNG，trial 和 final 为 Cycles EXR。示例见 assets/jobs.json。

## 一张单分给不同机器
先把每个客户的资产冻结到独立目录。同一信任范围可用一张总表，file 相对该目录，唯一 ID 含项目和镜头。不同权限域分开目录。将同一镜头派给同一类硬件，跨硬件先对比重叠测试帧。任务池是人工声明的能力，脚本不自动发现局域网设备。
```json
[
 {"id":"A-layout","file":"source/A.blend","preset":"preview","start":1,"end":96,"pool":"mini","device":"CPU","revision":"r2"},
 {"id":"B-metal","file":"source/B.blend","preset":"trial","start":101,"end":148,"pool":"mac","device":"METAL","revision":"r5"},
 {"id":"C-film","file":"source/C.blend","preset":"final","start":1,"end":48,"pool":"studio","device":"OPTIX","revision":"r7"}
]
```
每台机器安装相同 Skill 和 Blender 版本，挂载相同项目目录并在各自终端执行对应的一行，替换 PROJECT 为挂载路径。
```sh
python3 scripts/pipeline.py work PROJECT --pool mini --node mini01
python3 scripts/pipeline.py work PROJECT --pool mini --node mini02
python3 scripts/pipeline.py work PROJECT --pool mac --node mac01
python3 scripts/pipeline.py work PROJECT --pool studio --node gpu01
```
两台 mini 共同取 A 帧。mac01 单做 B，gpu01 单做 C。只有本机时全部设 local，按实际后端改 device。Workbench 的设备由 Blender 上下文决定。每台初始一个工作进程，先测单路再测两路固定样段，内存压力升高、持续换页或总吞吐下降就减回一路。剩余空间低于 20 GiB 停止领取新帧。

## 一致性和恢复
1. 使用支持跨主机原子创建目录与同目录重命名的共享文件系统。先在两机并发跑四帧样例并核对归属。网盘同步副本和对象存储不能充当锁。执行期间不要修改清单和源资产。统一插件、色彩配置、缓存和随机种子。每次切换外链、软件版本、缓存或色彩配置必须递增 revision。
2. 每帧建独占 .lock 目录，记录节点和进程，渲染后回读尺寸并提交结果和 SHA-256。worker 扫描一次退出，不常驻。多个 worker 完成后由主控统一 status，再补 work。强制断电后确认原进程已停止，移走对应残留锁备查后重跑。不会自动抢锁。异常解码、尺寸错误或后端不存在时查看帧日志。遇坏帧只移走对应输出；改了整个场景则应生成新版本。
3. 不把未烘焙的连续求解拆帧。不把要求不同专业软件的步骤塞进 Blender 队列。在 routing.csv 记录依赖、目标节点、上游输入、命令和验收凭证。上游完成才发布下游任务表。
4. Google Cloud 后续接入设计：按镜头打包不可变依赖和哈希，私有存储分发，按实际配额、设备、单价和费用上限规划批任务。每个计算实例下载本地副本，分配互斥帧段，输出按任务、帧和尝试编号写回。主控验哈希、去重、补缺、回收临时资源。本地分派包已能合并不同副本，云端 API 提交、身份、存储读写及释放逻辑仍需接入。当前没有配置账号、上传、开机或扣费。

## 单机、共享盘和离线副本

pilot 每个镜头抽首帧、中间相邻两帧和末帧，去重后实渲。reports/production.json 与同名 HTML 给出有效帧、缺帧、渲染版本、预计剩余帧盘量和机器时间。按相同画质的批次实测，不跨预设外推。机器秒会累加，不能把多进程机器秒直接当作交期；完整任务耗时见 reports/events。若需分机独立执行试片，先划出单台测试目录。

- 只有一台机器可用 run PROJECT --workers 1 --chunk 8。若单帧耗时远小于加载成本，增大 chunk 再比输出吞吐。同一 GPU 初次只跑一路。预留磁盘默认 20 GiB，可显式设置 --reserve-gib。超过预留仅说明可继续领取，不保证整个任务有足够空间。
- 原子共享盘用同一任务池分别启动，每个进程通过独占帧锁领取。主控统一等待、status、report、pack。不能用同步网盘抢锁。
- 离线副本只需一次分片，所有副本使用完全一致的源、任务定义和版本。不要把不同人的全部项目直接复制给每个节点。以下例子要求两份无历史帧的独立工作目录。

```sh
python3 scripts/pipeline.py run COPY_A --node mini01 --shard 1/2
python3 scripts/pipeline.py run COPY_B --node mini02 --shard 2/2
python3 scripts/pipeline.py collect MASTER --from-dir COPY_A
python3 scripts/pipeline.py collect MASTER --from-dir COPY_B
python3 scripts/pipeline.py status MASTER
```

## 多张订单一起派发

复制 templates/fleet.json 到私有队列目录。节点声明实际 Blender version、可用 devices、pools 和 workers。每个订单填本地 project、无客户姓名的 alias 和明确可访问该项目的 allowed 节点。路径相对于队列表所在目录，建议使用相对路径。只使用独立打包的标准 order 或 showcase 工程。分配前核图与授权。每个项目内的 BLEND 本身需要可交给对应节点，不能含不可外发的隐藏信息。

```sh
python3 scripts/dispatch.py split QUEUE/fleet.json OUT
# 只把 OUT/mini01 发给 mini01。其他机器同理。每个节点自行执行一次
python3 scripts/dispatch.py work OUT/mini01 --node mini01 --chunk 8
python3 scripts/dispatch.py work OUT/mini02 --node mini02 --chunk 8
python3 scripts/dispatch.py work OUT/desktop01 --node desktop01 --chunk 4
# 回传每台节点目录，在主控逐份合并
python3 scripts/dispatch.py merge QUEUE/fleet.json OUT/mini01
python3 scripts/dispatch.py merge QUEUE/fleet.json OUT/mini02
python3 scripts/dispatch.py merge QUEUE/fleet.json OUT/desktop01
```

只执行实际生成的节点。split 按授权、任务池、设备和 Blender 精确版本求交集，再按帧序号交错分片。少帧任务不一定派给所有机器。每台只分发本机 assignment、必要任务配置和完整的 BLEND；不打包业务记录、费率、台账和音轨。派发是整段分片，含已有试渲帧。需要保留已有样帧时优先使用共享盘；同一帧不同结果会中断归并。新帧元数据写入任务目录标识和 Blender 版本。旧版帧保留在原目录，缺少新版任务标识的帧不复用。新版本的渲染设置会切换到独立帧目录。merge 重算分配与输入标识，拒绝缺片和冲突，不直接调用远程脚本。主控核对所有项目 status 后逐单出包。

这套命令不会发现机器、开云主机、跨网络复制目录或回收实例。Google Cloud 等节点可在部署同版 Blender、脚本、依赖以后执行自己的离线任务，必须先核实际 GPU、上传许可、身份与预算。队列清单是路由说明，不承担网络鉴权。节点传输和存储权限另行管理。

## 对照两台节点的同一帧

在两个独立工作副本上跑同一镜头、帧号和分辨率，保留 EXR 与同名 JSON。可用 Blender 内置或独立安装了 bpy、NumPy 的 Python。不要把两份结果直接合入正式目录。

```sh
blender -b --factory-startup --disable-autoexec --python-exit-code 1 -P scripts/frame_compare.py -- A/000001.exr B/000001.exr --output comparison.json
```

先核每份文件的字节数和摘要，再通过 Blender 读浮点值。报告列出版本、后端、任务标识、色彩空间、RGB 平均绝对差与最大差、最大差像素的坐标及 alpha 差。坐标原点为左上角，从 0 开始。任务标识不同时另核源工程与参数。限制为不超过 4096 × 2304 的像素总量。报告只写新文件。

默认不设合格线。可按项目约定追加 --max-abs，所有通道最大绝对差超过上限时命令行脚本返回 1。输入或解码失败不做合格判断。同步检查相邻帧的明暗和闪烁。比较工具不会修改源结果或放宽归并的校验条件。评估扩容时记录同一批次逐张与并行的墙钟时间，分开统计准备和出包。多进程共用一块 GPU 可能更慢。

## 崩溃后恢复一帧

```sh
python3 scripts/pipeline.py locks PROJECT
python3 scripts/pipeline.py recover PROJECT --job motion --frame 27 --node mini01
python3 scripts/pipeline.py run PROJECT --node mini01 --pool local
python3 scripts/pipeline.py status PROJECT
```

只在持锁原机执行 recover。默认锁龄至少 30 分钟，--min-age-minutes 可调整，最小 1 分钟。只隔离指定镜头、节点和帧的本机锁。主进程和 Blender 子进程都须可确认已停止，锁记录须完整且没有变化。原锁和未完成帧保留在 reports/retired-locks，命令不杀进程。其他主机、未记录子进程、锁记录异常和 Windows 等不能确认进程状态的情况先人工核对，暂停相关节点并确认无写入后再隔离。不能仅凭锁龄强制覆盖。

执行批次先比较文件状态，结束时再重算源工程与依赖的 SHA-256。项目改版前冻结输入，禁止覆盖仍被其他节点读取的源数据。离线归并只接收原派发节点、版本和任务标识匹配的分片。
