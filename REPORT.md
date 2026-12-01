# Báo cáo Lab Day 17 — Agent Knowledge Base

**Họ tên:** Lê Hải Anh · **MSSV:** 2A202603986 

## 1. Khám phá corpus

| Section | Số trang | Section | Số trang |
|---|---:|---|---:|
| `timeline-js` | 24 | `best-practices` | 7 |
| `timeline-react` | 21 | `integrations` | 6 |
| `examples` | 13 | `about` | 5 |
| `features` | 12 | `graph-nexus` | 3 |
| `installing` | 10 | `site` | 1 |
| `basics` | 8 | **Tổng** | **110** |

- **Trang dài nhất / ngắn nhất:** Dài nhất `graph-nexus-timeline-js-api` (41.246 ký tự), ngắn nhất `examples-teammessages` (105 ký tự).
- **Số cặp gần trùng (Jaccard shingle 5 từ ≥ 0.5, khác section):** **16 cặp** (giữa `timeline-js-*` và `timeline-react-*`, ví dụ `handling-time` đạt 0.978, `time-zones` 0.967).
- **Top symbol:** `Chart.load` (12 trang), `Chart.layout` (10), `Chart.foreground` (8), `Chart.setProperties` / `Chart.expand` / `Chart.options` / `Graph.neighbours` / `Chart.merge` (6).
- **Nhận xét:** Corpus có nhiều trang gần trùng giữa JS và React làm tốn slot top-k của retriever; thông tin tính năng/ràng buộc bị rải qua nhiều trang (vd. `combos` vs `map-mode` ở `q09`, `3d-view` vs `map-mode` ở `q10`) và tồn tại mâu thuẫn trực tiếp giữa các trang (như `q11` về PDFKit).

## 2. Chunking, BM25, flat RAG

| Câu hỏi | Gold page | `fixed` top-6 có gold? | `heading` top-6 có gold? |
|---|---|---|---|
| `q01` (single_hop) | `graph-nexus-integrations-webgl` | 1.00 | 1.00 |
| `q06` (multi_hop) | `self-links`, `graph-centrality` | 1.00 | 1.00 |
| `q09` (cross_component) | `map-mode`, `combos` | 0.50 | 0.50 |
| `q11` (conflict) | `pdf-export`, `about-security`, `third-party-libraries` | 0.67 (2/3) | **1.00 (3/3)** |
| `q18` (multi_hop) | `deprecation-process`, `upgrading` | 0.50 | 0.50 |
| **Trung bình 23 câu có gold** | — | **0.920** | **0.935** |

`heading_chunks` tạo 808 chunk (median 386 ký tự) gọn hơn `fixed_chunks` (499 chunk, median 1200 ký tự) nên ít nhiễu ở ranh giới mục. Breadcrumb (`Title > H2 > H3`) gắn lại ngữ cảnh trang/mục vào từng chunk giúp khớp từ khoá tiêu đề khi query ngắn, còn `tokenize()` tách `camelCase` và `dotted.names` (`GraphNexus.webGLSupport` → `graph`, `nexus`, `web`, `gl`, `support`) giúp BM25 khớp cả tên API lẫn câu hỏi ngôn ngữ tự nhiên.

## 3. Agentic loop

| Câu | Số bước | Chuỗi hành động | Dừng vì |
|---|---:|---|---|
| `q01` (dừng ngay bước 1) | 1 | `answer()` | Đủ ngữ cảnh ngay từ search đầu |
| `q11` / `q06` / `q09` | 1 | `answer()` | Judge đánh giá đủ sau search đầu |
| `q24` (unanswerable) | 3 | `search("pricing...")` (+2) → `search("commercial...")` (+2) → `search("license...")` (+0) | Kẹt (không thêm bằng chứng mới), `sufficient=False` |
| `q25` (unanswerable) | 2 | `search("Svelte installation")` (+4) → `search("Svelte")` (+0) | Kẹt (không thêm bằng chứng mới), `sufficient=False` |

*(Ghi chú: với bộ retriever BM25 + `heading_chunks` đã đạt 93.5% recall ngay lượt đầu, các câu trả lời được như `q01`, `q06`, `q09`, `q11` đều dừng ở bước 1; các câu không có thông tin như `q24`, `q25` mới lặp 2–3 bước rồi dừng do kẹt).* Trung bình `agentic` tốn **2.3 LLM calls/câu** và **2184 in / 128 out token** (~**$0.0003/câu**), gấp **2.3×** số lần gọi và ~**2.1×** input token so với `flat` (1.0 call, 1051 in / 66 out, ~$0.0001/câu).

## 4. Compiled wiki

- **Dòng `CONFLICT:` tìm được** (trong `data/wiki/export.md`):
  > `- **PDF Dependencies:** One source states that PDF export requires no external dependencies [graph-nexus-features-pdf-export], while another explicitly lists PDFKit as a requirement [graph-nexus-integrations-third-party-libraries].`
  Kiểm tra trên trang gốc xác nhận chính xác: `graph-nexus-features-pdf-export.md` viết *"None. The PDF writer is built into Nexus..."*, trong khi `graph-nexus-about-security.md` và `graph-nexus-integrations-third-party-libraries.md` viết *"Using PDF chart export requires importing PDFKit and optionally SVG-to-PDFKit as third-party plugins."* Tổng cộng `_lint.md` phát hiện **12 dòng `CONFLICT:`** trên 22 trang chủ đề (và loại 16 trang gần trùng).
- **Chi phí index wiki (`out/index_costs.json`):** **132** lời gọi LLM, **190.543** token vào / **36.202** token ra (**$0.0335**).

## 5. Knowledge graph

| Loại node / quan hệ | Số lượng | Lớp |
|---|---:|---|
| Nodes: `Symbol` (266), `Page` (110), `Option` (105), `Feature` (94), `Value` (59), `Method` (56), `Library` (44), `Component` (38), `Mode` (30), `Event` (20), `Section` (11), `Object` (11) | **844** | deterministic + llm |
| Edges: `IN_SECTION` (110), `NEXT` (95), `LINKS_TO` (347), `MENTIONS` (434), `MEMBER_OF` (415) | **1.401** | `deterministic` |
| Edges: `CONFIGURED_BY` (185), `PART_OF` (167), `REQUIRES` (126), `DEFAULT_IS` (70), `INCOMPATIBLE_WITH` (26), `IGNORES` (24), `ALTERNATIVE_TO` (17), `REPLACED_BY` (16) | **631** | `llm` |
| Edges: `MENTIONED_IN` (870), `RELATED` (572) | **1.442** | `derived` |

- **Tỉ lệ triple bị loại:** Trong code không ghi log bộ đếm bị loại ra file nên chưa đo tự động phần trăm bị loại; chi phí build toàn đồ thị là 110 calls (`116.443` in / `46.246` out, **$0.0301**).
- **3 triple hữu ích nhất:**
  1. `Chart.layout -[CONFIGURED_BY]-> mode [graph-nexus-basics-layout-basics]` ("Setting mode to 'adaptive' when running chart.layout()...")
  2. `Chart.layout -[CONFIGURED_BY]-> fixed [graph-nexus-basics-layout-basics]` ("The fixed option fixes chosen nodes during chart.layout().")
  3. `Chart.layout -[REQUIRES]-> data [graph-nexus-basics-layout-basics]` ("it's almost always a good idea to call chart.layout() after you have loaded...")
- **1 triple sai lọt qua bộ lọc:** `Chart.layout -[REQUIRES]-> Promise [graph-nexus-best-practices-asynchronous-javascript]` với evidence *"These methods return a Promise, which is an object representing the st..."*. Lý do lọt: `REQUIRES` nằm trong ontology và chuỗi trích dẫn có thật trên trang (`evidence_ok` đạt), dù về ngữ nghĩa `chart.layout` *trả về* Promise chứ không *yêu cầu* Promise làm điều kiện tiên quyết.

## 6. GraphRAG

- **`q11` (mâu thuẫn PDF):** Subgraph có **197 nodes / 495 edges**; 6 trang lọt vào context của `graph`: `graph-nexus`, `graph-nexus-features-pdf-export`, `graph-nexus-about-security`, `graph-nexus-timeline-react-export`, `graph-nexus-basics-architecture`, `graph-nexus-best-practices-obfuscation-requirements` (đạt 2/3 gold pages — thiếu `third-party-libraries`, điểm `0.5` vì vẫn thiên về một phía). Trong khi `flat` top-6 lấy đủ cả 3 trang gold nhưng cũng chỉ đạt `0.5` vì context chunk rải rác không nhấn mạnh mâu thuẫn như `wiki` (`1.0`).
- **Bỏ hub cut-off (`HUB_DEGREE`):** Số node mở rộng tăng từ **197 → 322** (+63%) và cạnh từ **495 → 880** (+78%), kéo thêm nhiều trang không liên quan qua các hub bậc cao, làm loãng top-6 trang (vẫn giữ cùng 6 trang như trên nhưng tăng chi phí duyệt và nhiễu cạnh).

## 7. Benchmark

| system | accuracy | gold-page recall | latency (s) | LLM calls | tokens in / out | cost / q (USD) | errors |
|---|---|---|---|---|---|---|---|
| closed_book | 26% | 0% | 36.50 | 1.0 | 41 / 102 | 0.0000 | 0 |
| flat | 96% | 93% | 14.68 | 1.0 | 1051 / 66 | 0.0001 | 0 |
| agentic | 96% | 92% | 20.08 | 2.3 | 2184 / 128 | 0.0003 | 0 |
| wiki | 58% | 93% | 7.29 | 1.0 | 1247 / 45 | 0.0001 | 0 |
| graph | 80% | 83% | 2.92 | 1.0 | 2684 / 54 | 0.0003 | 0 |
| hybrid | 90% | 98% | 4.20 | 1.0 | 2843 / 52 | 0.0003 | 0 |

**Accuracy theo loại câu:** `closed_book` đạt 0–50% ở mọi nhóm; `flat` và `agentic` cùng đạt **96%** tổng thể (`agentic` thắng 100% ở `aggregation` nhờ `q07` đạt 1.0 vs `flat` 0.5); `wiki` chỉ đạt **58%** tổng thể vì nén thông tin làm mất chi tiết API (`q04`, `q12`, `q14`, `q15`, `q17`, `q21`, `q22`, `q23` đều 0.0) nhưng là **hệ thống duy nhất đạt 100% ở `conflict` (`q11`)** nhờ mục `CONFLICT:`; `hybrid` nâng recall lên **98%** (cao nhất) và accuracy từ 80% (`graph`) lên **90%**.

1. **Recall vs Accuracy:** Recall cao chưa đảm bảo đúng: `wiki` có recall 93% ngang `flat` nhưng accuracy chỉ 58% do bài tóm tắt lược bỏ thông số cụ thể; `hybrid` có recall 98% nhưng `q17` (`0.0`) và `q19` (`0.5`) vẫn sai/thiếu do các fact đồ thị thừa làm nhiễu generator.
2. **Điểm hoà vốn:** `wiki` ($0.0335 index) tốn ~1247 in / 45 out token/câu so với `flat` (1051 in / 66 out) nên **không bao giờ hoà vốn** so với `flat`; so với `agentic` (~$0.00027/câu vs ~$0.00014/câu), `wiki` hoà vốn sau khoảng **~258 câu**. `graph` ($0.0301 index) và `hybrid` tốn ~2.6× input token của `flat` (~$0.00029 vs ~$0.00013/câu) nên **không bao giờ hoà vốn** về chi phí token lúc hỏi.
3. **Bootstrap 95% CI (1000 lần lấy mẫu lại 25 câu):** `agentic - flat`: `[-6.0%, +6.0%]` (chứa 0); `flat - hybrid`: `[+0.0%, +16.0%]` (chứa 0); `hybrid - graph`: `[+2.0%, +20.0%]` (khác 0 có ý nghĩa); `flat - wiki`: `[+18.0%, +58.0%]` (khác 0 có ý nghĩa).
4. **Kiểm tra tay 5 câu của judge:** Đồng ý **5/5** (`flat q11 = 0.5` vì chọn một phía; `agentic q07 = 1.0` vì nêu đủ betweenness/PageRank/eigencentrality; `wiki q11 = 1.0` vì chỉ ra mâu thuẫn; `graph q14 = 0.0` và `hybrid q17 = 0.0` vì model trả lời *"The documentation does not cover this"* dù có đáp án). Thiên lệch tiềm ẩn: judge cùng họ model với generator có thể ưu ái văn phong tự sinh hoặc câu trả lời dài.
5. **Bonus — Global summaries (Louvain, 11 cộng đồng):** Chạy `global_answer` trên nhóm `aggregation`: `q21` đạt **1.0** (liệt kê đúng ≥ 5 ngôn ngữ WebGL không hỗ trợ), `q07` đạt **0.0** (tóm tắt cộng đồng nén mất chi tiết hướng cạnh của từng độ đo centrality).
6. **Giới hạn:** Cỡ mẫu nhỏ (25 câu, nhóm `conflict` chỉ có 1 câu); chạy 1 lần mỗi câu; 96 lượt đầu dùng `gemini-3.1-flash-lite` và 54 lượt cuối dùng `gemini-flash-lite-latest` do hết 500 RPD miễn phí; giá token trong `.env` là mức tham khảo ($0.10/$0.40 per 1M).

## 8. Khuyến nghị

Với một bộ tài liệu SDK thật của công ty, tôi sẽ chọn **`flat` RAG (dùng `heading_chunks` + BM25 tách `camelCase`), kết hợp `agentic` cho câu hỏi nhiều bước và chạy bước `compile_wiki` định kỳ chỉ để lint mâu thuẫn** vì trên corpus 110 trang, `flat` đạt **96% accuracy** với chi phí chỉ **$0.0001/câu** và không tốn chi phí index LLM. `graph`/`hybrid` tốn thêm chi phí index ($0.0301) và gấp ~2.6× token đầu vào nhưng chỉ đạt 80%–90% accuracy, chưa đáng đầu tư cho tài liệu API cỡ vừa trừ khi cần truy vấn quan hệ phức tạp hoặc phát hiện mâu thuẫn chéo giữa các trang.
