# OCR 真实 API 测试记录

日期：2026-10-14，Asia/Shanghai。用户授权测试 OCR 并从网上寻找图片，优先中文。本次使用后端 `.env` 中的 Key，真实请求官方 DeepSeek API；没有使用 fake 或 MockTransport。

本记录对应单独 OCR 阶段；随后用户授权完整真实验收，发现 OCR→字段提取任务失败及 R21 / High，最新整体验收结论见 [最终真实环境验收](final_real_environment_review.md)。以下 7 次调用数量不包含后续完整链路及 LLM 诊断请求。

**结论：密钥和真实 OCR 请求可用，中文关键文字与金额能识别；默认 30 秒在一张出租车发票上发生超时，暂不能宣称所有图片稳定通过。** 本轮只测试 OCR，不改业务源码或 `.env`，没有执行结构化提取、浏览器完整业务链路或写入用户资料库。

## 实测结果

| 样本 | 类型 | 当前默认请求结果 | 选定关键内容核对 |
| --- | --- | --- | --- |
| 中文登机牌 | PaddleOCR 官方中英文样本 | HTTP 200，2.98 秒，12 行 | 8/8：登机牌、福州、航班 MU 2379、日期 03DEC、序号及城市/登机口 |
| 中文手写收据 | 公开票据测试图，手写、印章及部分遮罩 | HTTP 200，3.12 秒，16 行 | 5/5：收据、2024年5月1日、房屋租金、支付宝支付、45000.00 |
| 中文增值税发票 | PaddleOCR 官方 KIE 样本，带彩色标注 | HTTP 200，6.71 秒，59 行 | 9/9：小米 Max、32GB、2016年06月12日、7485.00、6397.43、1087.57、-8.55、-1.45、17% |
| 中文出租车发票 | 公开拍摄测试图，有倾斜、印章及部分遮挡 | 响应头为 HTTP 200，但 OCR 结果在 30.04 秒超时，判为失败 | 默认调用未取得可采纳结果，不能算成功 |
| CORD 小票 | 非中文补充对照，暗光和褶皱 | HTTP 200，3.85 秒，8 行 | 9/9：按官方 CORD v2 test row 4 标注核对 3 个商品名、3 个行金额和 3 个总额/支付字段 |

关键匹配仅忽略空白和字母大小写，没有改金额、负号或日期数字。中文参考值通过原图目视确认；不是完整逐字标注集，也不是总体准确率。最初手工拼写的两个 CORD 商品名与票据不一致，已按官方标注更正，模型实际保留了原票据拼写，没有为该更正再次调用 API。

## 出租车发票的受控诊断

同一原图另外发起两次诊断，保留最初失败记录，没有自动重试：

| 测试参数 | 结果 | 返回用量 | 关键内容 |
| --- | --- | --- | --- |
| 只将测试实例等待预算改为 90 秒，原请求参数保持 | HTTP 200，40.06 秒，38 行 | prompt 1122、completion 7061、total 8183 tokens | 7/7 匹配：车费发票、2024-01-08、21:29、21:58、4.10、35.9、137.00 |
| 等待预算仍为 30 秒，仅测试请求增加 `thinking.type=disabled` | HTTP 200，2.84 秒，37 行 | prompt 1097、completion 249、total 1346 tokens | 相同 7/7 关键内容匹配 |

当前源码未明确设置 thinking，官方默认启用高强度思考；`temperature=0` 在思考模式中被忽略。[DeepSeek 官方思考模式说明](https://api-docs.deepseek.com/guides/thinking_mode/)。此次对照支持为抄录任务显式关闭思考的建议，但调用时的网络、排队和模型波动也会影响耗时，不能保证每张图固定 2.84 秒。两次成功返回的全文行数不同，也不能据关键字段匹配断言全文完全等价。

**新增待处理项 O02 / Medium：OCR 未显式关闭思考，默认 30 秒可能使部分有效图片失败。** 位置：`src/buycare/adapters/ocr/deepseek_vision.py` 请求 payload。复现：上述出租车图用当前默认参数超时；90 秒实例取得真实结果。建议只在 OCR 请求中显式设置非思考模式，保留严格 JSON、人工确认和等待上限，并补请求参数回归及中文实测。当前用户指令为先测试，本轮没有将诊断参数写入业务源码或配置，也没有修改字段提取模型策略。

## 范围与记录

- 5 张公开图片，4 张中文；共 7 次真实 OCR 请求，6 次成功返回，1 次超时。当前默认配置的首次测试为 4/5 成功；两个额外成功属于上述诊断，不能混为默认全通过。
- 六次成功返回累计记录 14219 total tokens；失败请求未取得 usage，不能据此判断失败请求无费用。未推算价格，也未记录密钥、完整远端正文或思考原文到项目报告。
- 直接运行项目实际 OCR factory/适配器，仅在测试进程加安全状态/用量观测；诊断改动仅在该进程内。没有替换网络传输或绕过 JSON/图片校验。原始 OCR 文本仅保存在本机临时测试目录。
- 没有将所选文字直接写入 Item，没有触及用户原截图，未安装 OCR 模型或制作 Docker。本轮业务源码不变，未重复无关 lint/build 或全量测试；此前核心 290/后端 258 和 lint/build 结果属于代码回归阶段。
- 真实电商订单截图、模糊/长页、多图组合、字段提取与前端完整云端链路仍待后续验收。本次样本测试不能替代这些范围。

本机记录目录：`C:/Users/admin/AppData/Local/Temp/aftercare-live-ocr-20261014/`。`live_ocr_results.json` 保留逐次结果、时间、选定字段检查和用量；图片及对应 `*.ocr.json` 供复核，不作为当前业务资料或交付源码。

## 样本出处

- [PaddleOCR 中英文通用 OCR 样本及输出](https://www.paddleocr.ai/main/en/quick_start.html)，下载 `general_ocr_002.png`；本机 `paddle_chinese_boarding_pass.png`。
- [receipt-helper 公开票据测试目录](https://github.com/megemini/receipt-helper/tree/main/test_images)，使用 `01_1.png` 和 `texi.jpg`；本机 `public_chinese_invoice.png` 实际为手写收据，`public_chinese_taxi.jpg` 为出租车发票。
- [PaddleOCR 官方增值税发票 KIE 示例](https://www.paddleocr.ai/v2.9/applications/%E5%8F%91%E7%A5%A8%E5%85%B3%E9%94%AE%E4%BF%A1%E6%81%AF%E6%8A%BD%E5%8F%96.html)，使用图片 `185381131-76b6e260-04fe-46d9-baca-6bdd7fe0d0ce.jpg`；本机 `public_chinese_vat_annotated.jpg`。
- [Donut 官方 CORD 小票样本](https://github.com/clovaai/donut/blob/master/misc/sample_image_cord_test_receipt_00004.png)，标注来自 [官方 CORD v2 数据集](https://huggingface.co/datasets/naver-clova-ix/cord-v2) test row 4；本机 `cord_receipt_00004.png`。

代码接入阶段证据见 [cloud_ocr_test_report.md](cloud_ocr_test_report.md)；当前真实服务结论以本记录为准。
