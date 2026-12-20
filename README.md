# Claworld 3D Factory

从单机 Blender 起步的跨行业三维制作 Skill。把模型、分帧渲染、验收与移交放在同一套可追溯流程中。增加执行节点时沿用同一任务表。

[技能入口](skills/industrial-3d-pipeline/SKILL.md) · [制作 SOP](skills/industrial-3d-pipeline/references/production.md) · [行业交付矩阵](skills/industrial-3d-pipeline/references/delivery.md) · [分流与恢复](skills/industrial-3d-pipeline/references/dispatch.md) · [更新日志](CHANGELOG.md)

## 安装和试用

Python 3.9+ 和 Blender。设置 BLENDER 指向可执行文件，或设置 BPY_PYTHON 指向装有 bpy 的 Python。Apple Silicon 实测为 bpy 4.5.3。已有桌面程序可跳过下面的可选运行时安装。

```sh
uv venv --python 3.11 ~/.local/share/industrial-3d-pipeline/env
uv pip install --python ~/.local/share/industrial-3d-pipeline/env/bin/python bpy==4.5.3
```

```sh
git clone https://github.com/David0936/claworld-3d-factory.git
cd claworld-3d-factory
python3 install.py
python3 tests/smoke.py
```

新会话输入「用 $industrial-3d-pipeline 做设备拆解样片，先核图纸和单位，给我灰模、镜头表、时间预算和交付表」。也可按技能入口直接执行命令。init 不覆盖同名文件，demo 仅供沙盒。正式项目替换 jobs.json 并提供自己的工程。

## 自动化范围

已实现 Blender 资产审查、Workbench 预览帧、Cycles EXR、按池领帧、校验与重跑。逐帧启动进程，重场景要实测加载成本。合成、专业格式导出、回读和归档按 SOP 执行。尚无 CAD/BIM 插件、自动扩容或云端任务提交。

每次迭代更新版本与日志，在具备 Blender 的机器运行测试并重新安装。GitHub Actions 检查版本和日志、语法与安装。项目另有独立日志模板。

## 商单结算

[结算说明](skills/industrial-3d-pipeline/references/settlement.md) · [空白台账](skills/industrial-3d-pipeline/templates/settlement.xlsx)

在仓库根目录执行 `python3 skills/industrial-3d-pipeline/scripts/pipeline.py ledger ~/Documents/3d-ledger`。只需 Python 标准库，不启动 Blender。分别选择接单期和回款期，按订单、流水、渠道核对。实际账本保存在私有目录，不随渲染任务或交付包分发。
