# 从市场快照到客户预览

在本技能目录下执行。使用 Python 3.9 或以上。命令只读写本地文件，不自动发布或联网。

## 每次新增委托

1. 运行下面的 market.py。使用生成的 HTML 查规则、筛选样本、查看服务文案。内置 catalog.json 是公开规则参考。私有快照可记录真实项目、账号阶段、当次资料日和本地链接。保留上一版快照和更新日志。
2. 在「录入新单」填写至少内部编号、平台和项目号。unknown 和留空表示待核，0 表示确定为零。打印将基准部位、毫米尺寸、工艺、最小壁厚、分件与切片责任分别写清。勾选范围须与许可相符。
3. 在浏览器导出 JSON，存入专用收件目录。网页不把表单保存在设备上，关闭前先导出。试算页面的示例数字与新单草稿分开。仅记录真实已知成本，待核字段不要套用示例。用 batch 批量导入，或用 import 导入单份。
4. 每单建档后查看「判断与试算.md」。业务状态通过 record 另行登记。看板需在实际进展后运行 board 刷新。字段、状态和交付衔接详见[订单说明](orders.md)。

```sh
D="$HOME/3d-private"
mkdir -p "$D/inbox"
python3 scripts/market.py templates/catalog.json "$D/商单工作台.html"
# 将导出的 JSON 放进 inbox 后再执行
python3 scripts/desk.py batch "$D/cases" "$D/inbox"
python3 scripts/desk.py board "$D/cases"
```

收件目录只放本次要处理的 JSON，和 cases 分开。batch 只看该层的普通 JSON 文件。完全相同的已有记录跳过，其他同编号或同平台项目号保留原件待核。成功建档的记录保留，若有失败项返回非零。每次导入结果写到 cases/_imports/，按日志修复并重跑。仅单人、单进程写同一份业务台账，避免不同人同时修改同一笔交易。

## 用明确选定的媒体做客户预览

在单独的作品集目录复制 templates/portfolio.json。每件作品包含中文与英文两套标题、简介、交付规格、使用界限、一个 image 及可选 video。替换为实际结果。内置文案对应配套的传动组件、山湖相框、纪念吊牌和单人书房示例。图像与影片路径相对该 JSON，且须位于同一目录树内。

```sh
W="$HOME/3d-private/portfolio"
mkdir -p "$W/media"
cp -n templates/portfolio.json "$W/works.json"
# 将已核对的 drive.png、drive.mp4、frame.png、tag.png、studio.png 放到 media 目录
python3 scripts/portfolio.py "$W/works.json" "$W/preview.html"
```

输出是一个可离线切换中文、英文、图像和视频的 HTML，含选定媒体的完整数据。PNG、JPEG 和 MP4 合计最多 64 MiB，较大媒体先在授权范围内单独生成轻量预览。只使用可公开的作品。脚本不会自动嵌入工程、报价、账户或路径，会拦截常见本机目录字样。仍需核对人脸、图纸、客户标识、照片定位信息、声音和发布许可。平台若不接收 HTML，按发布规格另选预览图或影片。网页不会主动发送任何内容。

## 制作适合手机阅读的中英 PDF

选用同一份已核过的 works.json 和静帧。可选的 reportlab 库只供该命令使用。模板用 print_detail 和 print_formats 放较短的两行规格或成对文案。每件作品一页，最后附需求说明。--first 从 1 开始，下面让第 2 件作品排在首页。视频只在 HTML 中播放。

```sh
python3 scripts/book.py "$W/works.json" "$W/preview.pdf" --first 2
# 非 macOS 或未安装系统黑体时改用支持中文、允许嵌入的 TrueType 字体
python3 scripts/book.py "$W/works.json" "$W/alternate.pdf" \
  --font "$W/Regular.ttf" --bold "$W/Bold.ttf" --index 0
```

TTC 字体的 --index 指定子字体序号。文案过长时缩短相应语言版本，再检查导出页面中的字形、金额、尺寸和交付边界。通用仓库只提供配置和样件生成脚本，原始媒体由本机另存。
