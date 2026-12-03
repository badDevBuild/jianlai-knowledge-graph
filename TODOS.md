# TODOS

## 已完成（近期收口）

### [已完成] 为数据工具函数补充单元测试
- **What**: 新增 `tests/test_ugc_and_normalizers.py`，覆盖 `character_merger.py`、`relation_normalizer.py`、UGC 接口（含 `submit_text` / `upload_image` / `my_submissions`）及 `review_ugc.py` 审核保护逻辑，通过 `python3 -m pytest` 运行。
- **Why**: 消除数据管道与 UGC 服务端零测试技术债务。

### [已完成] 卡片生成器通用化重构
- **What**: 将 `cardGenerator.ts` 与 `quoteCardGenerator.ts` 重构并统一复用 `taro-app/src/utils/cardUtils.ts`（与法宝/势力/对比卡片生成器保持同一公共工具层），并新增 `taro-app/tests/core.test.ts`（`npm test`）。
- **Why**: 消除 5 个卡片生成器间的重复 Canvas 绘制与文本排版逻辑。

## P3 — 可延后

### 深度分析 SDK 接入
- **What**: 接入第三方分析 SDK (如 Sensors Data 小程序 SDK) 替代 wx.reportAnalytics
- **Why**: wx.reportAnalytics 只提供聚合计数，无法做漏斗分析（分享→扫码→打开的归因链）
- **Effort**: M (human: ~1周 / CC: ~1小时)
- **Depends on**: 先用 wx.reportAnalytics 跑一段时间，确认确实需要深度分析
