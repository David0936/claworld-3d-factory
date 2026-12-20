# 任务分流

Python 3.9+。设置 BLENDER 指向桌面可执行文件，或 BPY_PYTHON 指向装有 bpy 的 Python。若无显式设置，先找 PATH、Mac 标准安装位置，再找 ~/.local/share/industrial-3d-pipeline/env/bin/python 和当前 Python。每次运行 work 启动一名执行者，按数组顺序取所属池的帧。默认 local。--node 指定节点名，--limit 1 只出一帧。项目初始化不会覆盖已有模板。status 复算校验和，未完退出非零。jobs.json 是数组，每项有唯一 id、相对 file、preset、start、end、revision、pool、device，选填 size 数组和整数 fps。test 为 160×90 Cycles CPU 小样，preview 为 Workbench PNG，trial 和 final 为 Cycles EXR。示例见 assets/jobs.json。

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
4. Google Cloud 后续接入设计：按镜头打包不可变依赖和哈希，私有存储分发，按实际配额、设备、单价和费用上限规划批任务。每个计算实例下载本地副本，分配互斥帧段，输出按任务、帧和尝试编号写回。主控验哈希、去重、补缺、回收临时资源。对象存储模式需要另外实现提交、身份、结果合并及释放逻辑。当前没有配置账号、上传、开机或扣费。
