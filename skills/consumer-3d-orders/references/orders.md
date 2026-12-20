# 一单一份私有记录

在技能根目录运行。示例用自建虚拟平台和虚拟单号，全流程无网络。Windows 可将 python3 换成 py，用本机绝对路径替换示例目录。

```sh
D="$HOME/3d-private/demo"
B="scripts/desk.py"
python3 "$B" import "$D" templates/example.json
C="$D/DEMO-001"
python3 "$B" screen "$C"
python3 "$B" record "$C" asked --proof 独立样例-询单01
python3 "$B" record "$C" quoted --amount 50 --proof 独立样例-报价01
python3 "$B" record "$C" funded --amount 50 --proof 独立样例-托管01
python3 "$B" board "$D"
```

**实际业务里禁止编造证据。** 每个独立验收付款节点单独编号。用平台订单号加里程碑号作 reference。按平台加编号查重，避免同一订单多次登记。new 生成待填表，import 导入按模板填好的单份 JSON。screen 将判断和试算输出到本目录。board 每次按现有目录重建跟进页。修改 brief 后重跑 screen 和 board。平台、引用、编号、币种建档后保持一致。

## 主要字段

|字段|如何填写|
|---|---|
|id、platform、reference|无姓名的代号、平台和稳定任务编号，链接作为编号时去掉鉴权和追踪串|
|buyer|individual 为个人，creator 为独立创作者，business 转企业，unknown 先问。转售属单独授权，不因平台可接个人就假定自用|
|service|asset 展示资产、image 效果图、motion 动画、print 打印数字件、repair 模型整理|
|scope|visual 展示、print_file 数字打印候选件、regulated 专业受监管成果、native 外部原生工程、physical 现场或实物、unknown 待核|
|title、purpose、inputs|对象及数量、使用动作、用户自有或已获授权的参考、单位基准。不要写账号密码或证件号|
|intended_use、licensed_uses|前者填 personal 自用、commercial 商业展示或内容创作、resale 转售，待核用 unknown。后者按已获许可列出相应数组。明确数字文件、打印实物能否各自转售，写入 license 原文摘要。文本提示只作补问依据，须核对合同|
|exclusive、designer_resale|前者为买方独占，后者为设计师可否另行上架作品。各填 true、false 或 null。买方的使用方式另填 intended_use。设计方上架权、公开展示授权与客户原始素材许可分别核对。不要按 Resell 标签推断买方用途|
|print_spec|打印件须写 dimension_basis 基准部位、dimension_mm 已确认的基准尺寸、process 工艺与材料、wall_mm 工艺要求最小壁厚、parts 分件配合和 slicing 切片试印责任。毫米值须为正数。既有订单无此项时见 templates/brief.json|
|geometry_only|只有 OBJ、FBX 使用。确认只交无材质的静态三角网格才填 true。需要贴图、层级、骨架或动画交给专业验证|
|formats、source_included|只写交付项的小写后缀数组。含 blend 时后者须为 true，未约定时用 null。源工程与独占授权分开|
|deadline、revision_rounds、acceptance|交期和时区、修改轮数、验收环境和可复核动作。角度、像素、面数、文件体积、误差或试印责任要可查|
|rights_confirmed、remote_only、proven_tools|素材授权、全程远程文件交付、现有工具已能满足项目验收。true 已确认，false 当前不满足，null 未核|
|platform_ready、payout_ready、protected_payment|卖家资格、本人所在地区收款条件、受保护付款方式。确认支付路径不等于实测到账，真实回款仍须流水|
|workflow|manual 全人工、assisted AI 辅助、generated 生成式交付；描述真实环节|
|platform_ai、buyer_ai|分别记录 allow 允许、forbid 禁止、disclose 需声明、unknown 未知。客户要求全人工时不能仅切换字段继续用 AI|

## 费用

pricing 用同一币种。currency 是三位代码，采用两位小数；不自动换汇。budget 仅填固定总价或可比的整单上限，不能将时薪或平均投标价直接填成总预算。hours 与 revision_hours 分别计制作和沟通返修，hourly 为内部时薪，direct 合计外包、投标、素材、机时及其他直接成本。使用工业技能实测报告时只转入对应机器成本，不要把已含人工的合计再加一次。费率 rate 和目标毛利率 target_margin 均为小数。

佣金先按平台比例四舍五入到分，再套最低额 minimum 和封顶 cap。固定扣费 fixed 与分摊提现换汇成本 payout 在佣金之外单独相加。无封顶填 cap 为 null。确定免费才填 0，其余未知项保留 null。fee_checked 表示已在该交易类型核实。未复核时显示的金额只作情景演算。累进费率或限时优惠要按该单有效档位拆分核实，不用一条比例掩盖不同口径。

最低报价为能满足「预计净回款 × (1 − 目标毛利率) ≥ 预算总成本」的最小分位数。按当前预算给出佣金、扣佣余额、净回款、毛利和扣直接成本后的每小时可分配金额。提现成本未知时保留可推算的扣佣余额，不填净回款。实际税费、退款和汇率按流水处理。虚拟样例中，总价 50 美元，2.5 小时按 10 美元计，其他成本 3，佣金 10%，额外扣费 1，目标毛利 30%。预计净回款 44，毛利 16，底价 45.56。

可用总人工分钟数取「（净回款 ×（1 − 目标毛利率）− 直接支出）× 60 ÷ 内部时薪」向下取整，小于零时显示 0。内部时薪为零或条件不全时保留待核。上述样例最多 166 个完整分钟，包括沟通、建模、改稿和交付。若剩余时间不足，先拆首件或重谈，不直接承诺整批。

## 状态和证据

主路径为 lead → asked → quoted → funded → making → preview → delivered → accepted → clearing → paid → archived。资料齐全可直接 quoted，不需要样稿时 making 可直接 delivered。返修走 revising。发生争议记录 dispute，未承接记 passed，撤单 cancelled，退款 refunded。退回、补款、部分提现和多笔回款的财务事实以独立台账为准。paid 的金额填当阶段实际净到账，未齐款保留 clearing。退款后该里程碑只能归档。继续制作时按剩余范围和余款另建里程碑，凭真实新报价和托管记录衔接，不能把退款金额再作为新增收入。

record 仅保存用户已核验的事实，需填写 --proof 指向本地凭证索引。quoted 和 funded 用本阶段订单毛额，paid 与 refunded 用当次实际收款和退款的正额。每次生成新的 events/序号.json，保留当时 brief 快照。重放时核对状态顺序、单号、币种和快照摘要。最后一次报价和托管的订单、金额必须一致，先在 quoted 更新为最终约定。托管后移交制作按整份 brief 核对，变更须恢复确认稿或另立里程碑。内部实际成本记入独立台账。每次 revising 消耗一轮，约定轮数之外先区分原约定的质量修复和新增要求。质量修复在原凭证补充，不收取额外费用；增项按新约定登记。脚本无法验证站外证据真伪，不能用作不可篡改的审计系统。

## 生产移交

在已托管且当前范围匹配后执行。示例的源文件须有 Product 集合和相机。修改范围要另建已确认里程碑。共享机器只获得制作工程和必要字段，素材本身要先脱敏。

```sh
python3 scripts/desk.py handoff "$C" ~/3d-production/DEMO-001 --source ~/packed.blend --collection Product --size 1600 1000 --preset trial
P="../industrial-3d-pipeline/scripts/pipeline.py"
python3 "$P" audit ~/3d-production/DEMO-001
python3 "$P" pilot ~/3d-production/DEMO-001
# 确定试片后，多帧任务再执行 run
python3 "$P" run ~/3d-production/DEMO-001
python3 "$P" status ~/3d-production/DEMO-001
python3 "$P" pack ~/3d-production/DEMO-001
```

交付前补充脱敏验收说明。纯模型跳过 pilot；多帧在试片通过后再 run。音频、尺寸、帧范围、画质和设备分别用 --audio、--size、--frames、--preset、--device。业务目录、生产目录和财务目录互相独立。移交动作本身不会更改平台状态。
