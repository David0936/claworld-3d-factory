# Claworld 3D Factory

单机 Blender 就能开始。用两个可独立安装的 Codex 技能，把个人委托从筛选、询单、报价、托管，一直跟到制作、并行渲染、文件验收和实际回款。每次迭代见[更新日志](CHANGELOG.md)。

|要做的事|入口|
|---|---|
|个人商单、平台、费用与授权|[consumer-3d-orders](skills/consumer-3d-orders/SKILL.md) · [市场准入](skills/consumer-3d-orders/references/market.md) · [业务记录](skills/consumer-3d-orders/references/orders.md) · [离线工作台与作品集](skills/consumer-3d-orders/references/workspace.md)|
|建模、文件、动画和镜头|[industrial-3d-pipeline](skills/industrial-3d-pipeline/SKILL.md) · [制作 SOP](skills/industrial-3d-pipeline/references/production.md) · [行业矩阵](skills/industrial-3d-pipeline/references/delivery.md) · [建单与回读](skills/industrial-3d-pipeline/references/orders.md)|
|多项目、多机和费用|[派单与恢复](skills/industrial-3d-pipeline/references/dispatch.md) · [内部成本](skills/industrial-3d-pipeline/references/costing.md) · [分期对账](skills/industrial-3d-pipeline/references/settlement.md) · [空白台账](skills/industrial-3d-pipeline/templates/settlement.xlsx)|

## 安装

```sh
git clone https://github.com/David0936/claworld-3d-factory.git
cd claworld-3d-factory
python3 install.py
```

需要 Python 3.9 或以上。默认同步两项到 `$CODEX_HOME/skills`，未设 CODEX_HOME 时使用 `~/.codex/skills`。只安装一项可加 `--only consumer-3d-orders` 或 `--only industrial-3d-pipeline`。有差异的旧技能移入同级 skill-backups 保留。新会话可以直接说：

> 用 $consumer-3d-orders 评估这条定制需求，核授权、资格与净收入，给我一份未发送的询单草稿。
> 用 $industrial-3d-pipeline 检查这份已打包 BLEND，先做首件、成本估算和交付表，确认后再分派。

## 无需 Blender 就可试用的功能

```sh
C=skills/consumer-3d-orders
P=skills/industrial-3d-pipeline/scripts/pipeline.py
python3 "$C/scripts/market.py" "$C/templates/catalog.json" ~/3d-private/市场工作台.html
python3 "$C/scripts/desk.py" import ~/3d-sandbox/cases "$C/templates/example.json"
python3 "$C/scripts/desk.py" board ~/3d-sandbox/cases
python3 "$P" ledger ~/3d-private/finance
```

工作台可浏览公开渠道、分类筛选、查授权、试算净回款、复制文案和导出本单 JSON。用 `desk.py batch` 导入私有目录。示例使用虚拟数据，不混入正式台账。账号状态、客户文件、私有价格与真实订单留在仓库之外。网站注册、身份核实、报价发送、资金操作和实际发布均不由这些脚本执行。

客户预览可用 [作品集生成命令](skills/consumer-3d-orders/references/workspace.md) 制作中英双语离线 HTML，或用可选的 ReportLab 输出手机 PDF。预览仅使用明确挑选的图片、影片和说明。每次出包后主控用 `pipeline.py journal` 核对本地记录与归档文件，再写项目变更和回退点。

## Blender 与影片

桌面版可设置 `BLENDER` 指向可执行文件，或者用 `BPY_PYTHON` 指向带 bpy 的解释器。Apple Silicon 实测 bpy 4.5.3 LTS。可选本地环境如下。

```sh
uv venv --python 3.11 ~/.local/share/industrial-3d-pipeline/env
uv pip install --python ~/.local/share/industrial-3d-pipeline/env/bin/python bpy==4.5.3 imageio-ffmpeg
```

MP4 需 FFmpeg 和 ffprobe。必要时设 `FFMPEG` 和 `FFPROBE`。未指定 FFmpeg 时优先查找上述隔离环境的 imageio-ffmpeg，再查系统路径。ffprobe 需另备。优先 libx264，无该编码器时退到 MPEG-4 Part 2。按合同复核实际编码。下面的四帧试跑只用 Blender。

```sh
P=skills/industrial-3d-pipeline/scripts/pipeline.py
J="$HOME/3d-sandbox/first"
python3 "$P" init "$J"
python3 "$P" demo "$J"
python3 "$P" audit "$J"
python3 "$P" run "$J" --workers 1 --chunk 4
python3 "$P" status "$J"
python3 "$P" report "$J"
```

生产首件用 order 或 showcase。仓库内有可再生成的传动拆解、山湖相框、浮雕吊牌、单人书房四个示例脚本。相框可传入纸卡尺寸和单边余量。BLEND、GLB、单壳毫米 STL、几何型静态 OBJ/FBX、PNG、EXR、MP4 可按约定创建和核验。绑定 FBX、原生 CAD/BIM、实机打印和施工设计须另外验证。未完成的外部格式会阻止完整出包。

## 机器增加后

在支持原子锁的共享目录中同时领帧，或用 [fleet.json](skills/industrial-3d-pipeline/templates/fleet.json) 与 dispatch.py 按授权节点、设备和版本拆分多张订单。每个副本只分发对应工程。归并校验分片、任务标识、来源节点和校验和。脚本不自动发现电脑或创建云实例。远端传输、Google Cloud 身份与计费及跨机色彩一致性需要实际环境验收。

## 验证

基础检查由 GitHub Actions 运行，含版本、更新日志、安装和离线业务测试。以下测试直接在仓库根目录运行。

```sh
python3 tests/desk_test.py
python3 tests/costing_test.py
python3 tests/recovery_test.py
python3 skills/industrial-3d-pipeline/scripts/stl_probe.py --self-test
# 需要已安装的 Blender 或 bpy
python3 tests/smoke.py
python3 tests/dispatch_test.py
# 同时需要 FFmpeg、ffprobe
python3 tests/integration.py
```

修改时按 [维护规则](AGENTS.md) 更新版本、日志和有关命令，记录实测范围、未测范围及回退点，并重新安装。生产目录和私有业务目录各自保存版本与证据。
