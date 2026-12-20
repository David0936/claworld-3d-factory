---
name: industrial-3d-pipeline
description: 跨行业三维建模与 Blender 任务分派。用于工业产品、文创打印、厂区、BIM、机械、空间复原、动画和数字孪生的交付规划，批量渲染、Mac mini 多机分帧、断点续渲、工程格式验收、机时估算和商单结算。单机可独立运行。
---

# 从制作要求到可回读的三维工程

以本文件所在目录定位脚本。先看项目已有约定和更改记录。按实际需求选择阶段，保留原始资料和现存版本。客户信息、报价、资金流水和素材不得进入公开仓库。只做咨询或核算时不要启动 Blender。

1. **明确用途。** 读 [行业交付矩阵](references/delivery.md)，区分展示、交换、可编辑原生工程和生产设计，定义验收动作。真实工厂可结合已安装的 factory-3d-delivery 核现场资料。个人委托先用同级 consumer-3d-orders 筛单。两项均非独立运行的前置依赖。
2. **建单。** 读 [建单与出包](references/orders.md)。空白工程用 init 并替换示例任务。已有独立打包的 BLEND 用 order，生成订单、镜头、路由和证据目录。外部软件格式登记专业节点，未完成时不出完整交付包。
3. **制作与自审。** 读 [制作 SOP](references/production.md)。先核资料、尺寸和不确定性，灰模对位、首件审查、再批量扩展。修改后重新审查和出图，用相同机位比较。根据试片估算质量、并发和储存需求。
4. **渲染调度。** 读 [任务池与分派](references/dispatch.md)。先 audit、plan、pilot。冻结依赖和修订号，涉及连续模拟先烘焙。单机默认一进程，先小样再扩大。多单可用 dispatch.py 拆成按节点隔离的任务目录。只在用户授权范围内进行长渲染、外传或云端计费。
5. **交付。** status 校帧，report 生成工时与缺帧报告。人工验图，按 order.json 明确选择的成果 pack 和 verify。核对目标软件、比例、文字、许可、连续性和客户使用条件。主控用 journal 写项目 CHANGELOG，补齐依据、版本、结果、未测点和恢复办法。修改技能时同步维护仓库版本和更新日志。

打印文件可运行 `scripts/stl_probe.py` 独立抽查。脚本 `photo_frame.py` 展示同款多尺寸如何分别出单。若要比较不同版本或不同设备上的 Cycles 同帧，用 `scripts/frame_compare.py` 和配套的帧记录。细节分别见建单说明和分派说明。

## 单独报价或结算

估价读 [机时和成本](references/costing.md)，按私人费率表运行 costing.py。对账读 [结算说明](references/settlement.md)，用 `python3 scripts/pipeline.py ledger 私有目录` 创建空白台账。预算、平台待结和实际收款分列，样本与真实台账分开。

## 四帧环境试验

在本技能目录执行。只需测试环境时停在最后一行。

```sh
P=scripts/pipeline.py
python3 "$P" init ~/3d-sandbox
python3 "$P" demo ~/3d-sandbox
python3 "$P" audit ~/3d-sandbox
python3 "$P" plan ~/3d-sandbox
python3 "$P" work ~/3d-sandbox --limit 1
python3 "$P" run ~/3d-sandbox
python3 "$P" status ~/3d-sandbox
```
