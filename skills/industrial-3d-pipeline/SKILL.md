---
name: industrial-3d-pipeline
description: 用于跨行业三维建模、工业产品、厂区、BIM、机械、建筑复原、动画和数字孪生交付，尤其适合 Blender 批量渲染、Mac mini 多机分流、断点续渲、渲染农场规划、工程格式验收和三维商单结算对账。单台机器即可使用。
---
# 从订单到可复建的三维工程

依用户当前目标选择阶段。只咨询就给方案，指定初始化只做检查和样件，已有项目先读项目约定与版本记录，避免重建。用本文件所在目录定位 scripts。所有客户数据保存在独立项目，不写进 Skill 或公开仓库。

涉及接单比价、商单结算参考、平台待结、退款或回款时，读 references/settlement.md。只做结算时跳过建模和渲染。外部样本与实际台账分开，缺失的逐单对应关系保留待核。按需运行 `python3 scripts/pipeline.py ledger 私有目录` 创建空白账本。

1. 读 references/delivery.md，按客户实际要完成的动作拆分交付物，填项目 brief.md。区分展示、交换、可编辑原生工程与生产设计，明确缺失工具。真实工厂结合已安装的 factory-3d-delivery 核实现场。没有该技能也可独立执行。
2. 读 references/production.md，先核资料、尺寸与来源，灰模对位、首件、模块化扩展，逐阶段实际出图自查。首次用下列命令在独立沙盒验证环境。正式项目用 init 后替换 jobs.json，避免混入 demo。
3. 读 references/dispatch.md，先 audit 和 plan，按实际软件能力、资源和预算排队。默认单机单进程。已有外部依赖必须冻结版本。明确错误先修复。需要连续模拟先烘焙。先短样，再全片。仅在用户已明确授权的范围内做长渲染、外发、云端计费。
4. 按 status 校验并人工核图，合成、回读、打包、空目录复建。每次迭代更新项目 CHANGELOG.md，给出成果路径、测量结果、推定项、未测软件与恢复命令。修改本技能时同步更新维护仓库的版本和变更记录。

在本技能目录运行，替换路径。demo 创建测试工程，work 真的执行渲染。
```sh
python3 scripts/pipeline.py init ~/3d-sandbox
python3 scripts/pipeline.py demo ~/3d-sandbox
python3 scripts/pipeline.py audit ~/3d-sandbox
python3 scripts/pipeline.py plan ~/3d-sandbox
python3 scripts/pipeline.py work ~/3d-sandbox --limit 1
python3 scripts/pipeline.py work ~/3d-sandbox
python3 scripts/pipeline.py status ~/3d-sandbox
```
