# X Content (xteam): bot tìm tin nóng và viết nháp bài X

Bot Telegram dùng chung cho một nhóm người: tự quét tin crypto / Web3 (quốc tế + Việt Nam), chọn tin đáng viết, gửi bản tin mỗi sáng.
Bot **không bao giờ đăng lên X**: mọi người tự viết / copy rồi đăng.

## Cách ly

- Token riêng `XTEAM_BOT_TOKEN`, database riêng `data/xteam.db`.
- Không import Termii, bot chính, bot khách; không mở `data/agent.db` hay `data/guests.db` (có test kiểm).
- Chỉ đọc nguồn công khai. Đọc X (chặng 3) bằng tài khoản clone, hồ sơ Chrome riêng `xteam/xbrowser.py` (không phải tài khoản Anii).
- Termii đọc được tình trạng X Content (`xteam/status.py`, database mở chế độ chỉ đọc); X Content không đọc gì của Termii.

## Lệnh (tiếng Anh)

`/news` 5 tin nóng chưa xem · `/mine` tin đã nhận + bài nháp · `/settings` ngôn ngữ, Premium, trang X, nguồn, người dùng ·
`/add <link>` thêm nguồn (KOL trên X, Telegram, RSS) · `/feedback` góp ý · `/scan` quét ngay. Ẩn (vẫn dùng được): `/sources`, `/addsource`, `/users`, tên cũ `/tin /quet /nguon`.

## Viết bài (chặng 2)

- Lần đầu: bot hỏi ngôn ngữ (English / Tiếng Việt) và có X Premium không. Đổi trong /settings.
- Bấm số → Nhận / ✍️ Viết bài → `ai.py`: AI viết 1 bài bình luận có góc nhìn (không tóm tắt khô), paraphrase, chỉ dùng dữ kiện trong
  nguồn (đọc cả bài báo gốc) → một AI KHÁC soát lại với nguồn và sửa → code kiểm số liệu không có trong nguồn, từ lùa gà, độ dài
  theo cách X đếm (chữ có dấu tiếng Việt như ạ ế ữ và emoji tính 2; không Premium tối đa 280).
- Ảnh: `photos.py` lấy ẢNH GỐC của tin (RSS media:content / enclosure, ảnh bài Telegram, ảnh bài X, og:image bài báo), bỏ ảnh nhỏ /
  logo / trùng, gửi album ≤4 ảnh kèm tên nguồn để chọn (Anii chấp nhận dùng ảnh báo). Nút 🎨 Ảnh AI (`images.py`, Antigravity) khi cần,
  phong cách ảnh báo chí thật, không vẽ người thật.
- Nút: Viết lại / Ngắn hơn / → EN|VI / 🖼 Ảnh gốc / 🎨 Ảnh AI / ✓ Đã đăng. Hạn mức mỗi người mỗi ngày: 15 lượt viết, 6 ảnh.
- AI chạy bằng gói đăng ký (Claude Code sonnet → Antigravity → Codex), chặn khóa API như Termii; bên nào hết lượt nghỉ 3 giờ.

## Giọng văn riêng (`voice.py`)

- Đặt trang X trong /settings → bot đọc ~30–40 bài của CHÍNH CHỦ (Mint học từ bài Mint, Anii từ bài Anii) (bỏ repost, bài ghim, bài ngắn) bằng tài khoản clone, Antigravity tóm
  thành hồ sơ giọng văn (tiếng Việt, ≤170 từ + 3 câu mẫu) + lưu 6 BÀI THẬT làm mẫu + độ dài thường ngày. Người viết đọc cả hồ sơ lẫn
  bài mẫu (bắt chước cách nói, không lấy nội dung), emoji theo thói quen chính chủ (≤4), giữ câu nhận định; luật cứng vẫn thắng.
- KHÔNG học từ bài đăng nguyên văn bản nháp của bot (giống ≥90%): bot tự học từ chính nó sẽ trôi dần về giọng AI.
  Học từ bài chủ tự viết + bài chủ đã sửa (kèm cặp "bản nháp → bản đăng", AI tóm "khi sửa, tác giả thường…").
- Dưới 8 bài dùng được → giọng trung tính. Mỗi tuần chỉ KIỂM TRA: có ≥3 bài tự viết / đã sửa mới thì học lại, không thì giữ hồ sơ cũ
  (không tốn lượt AI). "Học lại ngay" thì luôn học. Lỗi thì cách 6 giờ mới thử lại.
- /settings: Xem giọng văn (+ Học lại ngay), Sửa giọng văn (lời dặn thêm, "xoá" để bỏ), Giọng: trung tính / theo X.
- Thử thật @ThuanCapital: 33 bài, 41 giây; bài viết ra mở 🚨 + số liệu đúng kiểu tài khoản đó.

## Tự chỉnh bot (Anii cho mọi người được duyệt tự dùng, 01/12/2026)

- **Tầng 1, nhắn tự nhiên** (`ai.tune`, chỉ gọi khi tin có dấu hiệu muốn chỉnh): "bài tin tức đừng gọi bros", "viết bằng tiếng Anh",
  "tắt nguồn Blogtienao" → bot tự áp dụng cho CHÍNH người nhắn (lời dặn giọng văn / ngôn ngữ / bật tắt nguồn), báo "✓ …" + nút Hoàn tác.
- **Tầng 2, `/fix <mô tả>`** (`selffix.py`, dùng lại khung tự cập nhật của Termii): bot nhắc lại yêu cầu, hỏi xác nhận →
  Claude Code (gói, không khóa API; bận thì Codex) sửa trong bản nháp git worktree (không có data/, .env), CHỈ được sửa xteam/,
  xteam_bot.py, tests/test_xteam.py (ra ngoài là bỏ) → chạy toàn bộ test → người yêu cầu bấm Áp dụng (gộp, test lại, hỏng thì tự trả về,
  X Content tự khởi động lại) / Xem thay đổi / Bỏ. Chủ bot được báo im lặng trong X Content + nút Hoàn tác. Termii "X Content sao rồi"
  liệt kê các lần sửa code trong ngày. Tối đa 10 lần / ngày cho cả nhóm, mỗi lúc 1 việc. Không bao giờ đẩy lên GitHub.
- **Không hứa suông**: mỗi việc /fix có trạng thái (đang sửa / chờ áp dụng / bị gián đoạn / đã áp dụng / đã bỏ / đã hoàn tác).
  Bot khởi động lại giữa chừng → báo "bị gián đoạn" + Làm lại / Bỏ. Chờ áp dụng 6 giờ → nhắc 1 lần, 2 ngày → tự bỏ + báo.
  `/fix` không kèm gì → hiện việc đang dở. AI chat bị cấm nói "em sẽ làm": chỉ nút bấm mới làm thật.

## Chat với AI

- Nhắn gì cũng được: AI trả lời (Antigravity trước, gói Google; bận thì Claude / Codex; không khóa API), kèm tin nóng hôm nay làm ngữ cảnh,
  nhớ 10 lượt gần nhất (mất khi bot khởi động lại). 40 tin chat / người / ngày, tối đa 2.000 ký tự mỗi tin.
- Trả lời (reply) vào bài nháp của mình → bot sửa bài theo lời dặn (tính lượt viết, vẫn qua khâu soát).
- Trả lời vào tin chi tiết → hỏi về tin đó (AI đọc bài nguồn). Chỉ dán link → gợi ý thêm nguồn, không tốn lượt AI.

## Tự chạy, không cần ra lệnh

- Nguồn lỗi 6 lượt liền (~12 giờ) → tự tạm tắt, báo chủ bot 1 dòng.
- Góp ý: /feedback → chủ bot bấm Làm / Để sau / Không → người góp ý được báo. Việc "Làm" → Paradev automation 4.3 (docs/PARADEV.md).

## Ai dùng được

- Chỉ người trong danh sách, nhắn riêng với bot (không dùng trong nhóm Telegram: ai thêm bot vào nhóm thì bot tự rời).
- Người mới gõ `/start` → mọi người đang dùng nhận thẻ **Cho phép / Từ chối**. Người lạ chưa duyệt thì bot im lặng.
- **Ai đã được duyệt cũng có toàn quyền**: duyệt / gỡ người (`/nguoidung`), thêm / tắt / bật nguồn (`/nguon`, `/themnguon`).
  Gỡ ai thì những người còn lại được báo 1 dòng. Chủ bot (`XTEAM_ADMIN_IDS`, mặc định `ALLOWED_TELEGRAM_USER_IDS`) không ai gỡ được.

## Bản tin và nhận tin

- 08:00: mọi người nhận **cùng một** Top 5 (1 thông báo mỗi ngày).
- `/tin` và nút "Thêm 5 tin": chỉ gửi cho người bấm, không làm phiền ai.
- Bấm số → chi tiết + nguồn + nút **Nhận tin này**. Mỗi tin chỉ một người nhận. Ai nhận thì mọi bản tin có tin đó, ở mọi người,
  tự sửa thành "✓ Mint nhận" (sửa tin nhắn cũ, Telegram không báo). Người nhận có nút **Trả lại**.
  Tin đã có người nhận không đưa vào danh sách mới.

## Các vai (mỗi vai một file)

| Vai | File | Việc |
|---|---|---|
| Trinh sát | `sources.py` | Đọc RSS / Google News / kênh Telegram công khai (t.me/s/…) / CoinGecko. `BUILTIN`: nguồn có sẵn |
| Biên tập | `rank.py` | Gom tin trùng, chấm điểm độ nóng, chọn Top 5, viết dòng "vì sao nóng" |
| Lưu trữ | `store.py` | Tin 7 ngày, nguồn, người dùng, bản tin đã gửi (+ mã tin nhắn để sửa), ai nhận tin nào |
| Người viết + Người soát | `ai.py` | Viết 1 bài, AI thứ hai soát, code kiểm số / từ cấm / độ dài |
| Hoạ sĩ | `images.py` | Ảnh minh hoạ qua Antigravity |
| Đọc X | `xbrowser.py` | Hồ sơ Chrome riêng cho tài khoản clone (đăng nhập: `python -m xteam.xbrowser login`) |
| Theo dõi + tự học | `track.py`, `learn.py` | Bài đã đăng + lượt xem; điểm tự chỉnh theo dữ liệu |
| Báo cáo cho Termii | `status.py` | "X Content sao rồi" (chỉ đọc) |

## Chấm điểm (không dùng AI)

Điểm = số báo cùng đưa tin (tối đa 6) + loại tin (hack, ETF, pháp lý, niêm yết, airdrop/testnet, gọi vốn, thâu tóm, unlock, thanh lý, kỷ lục, chính sách)
+ nhắc coin đang nóng trên CoinGecko, rồi giảm một nửa sau mỗi 12 giờ. Tin dự đoán giá / quảng cáo bị trừ.
Mỗi bản tin: tối đa 1 tin kiểu "giá lên / xuống", luôn có ít nhất 1 tin tiếng Việt nếu có.

## Lịch

Quét mỗi 2 giờ. Bản tin Top 5 lúc `XTEAM_BRIEF_AT` (mặc định 08:00). Mac tắt tới quá trưa thì bỏ bản tin hôm đó (không gửi tin cũ).

## Lộ trình

1. **Chặng 1 (đang chạy):** quét + bản tin Top 5 chung + nhận tin đồng bộ + duyệt người + thêm / tắt nguồn.
   Nguồn có sẵn: 7 báo crypto quốc tế, Google News EN / VN, Blogtienao, kênh Telegram Coin68, Upside (Coin98), Wu Blockchain, CoinGecko.
2. **Chặng 2 (đang chạy):** viết 1 bài + soát + ảnh + Đã đăng + /mine + /feedback + Termii đọc tình trạng.
3. **Chặng 3 (đang chạy):**
   - Nguồn X: dán link X List (`x.com/i/lists/…`) hoặc trang KOL (`x.com/<tên>`) vào /addsource. Đọc lần lượt bằng tài khoản clone,
     bỏ bài ghim / bài chỉ ghi nguồn; bài ≥50.000 lượt xem có nhãn "lan truyền trên X".
   - `track.py`: 3 giờ một lần đọc trang X của mỗi người (đặt trong /settings), tự ghép bài đã đăng với bản nháp (trùng ≥50% và
     ≥3 từ có nghĩa, nháp viết trước lúc đăng), ghi lượt xem / thích; /mine hiện lượt xem.
   - `learn.py`: mỗi ngày tự học từ tin được nhận (7 ngày) + lượt xem so với trung vị của từng người → cộng / trừ tối đa ±0.8 điểm.
   - Tin cực nóng: luôn bật cho mọi người, chỉ chuyện BẤT NGỜ LAN RẤT NHANH: xuất hiện < 2 giờ mà đã ≥6 nguồn, hoặc bài X ≥200k xem,
     hoặc vụ hack ≥3 nguồn. Ngày thường nhiều nhất 3 nguồn / 2 giờ đầu (đo 01/12), nên ngưỡng 6 chỉ bắt chuyện bất thường.
     Gửi ngay cả đêm nhưng im lặng (23h–7h, không chuông). Chặn an toàn 5 tin/ngày. Báo / Telegram quét 30 phút, X quét 2 giờ.
   - Tài khoản clone bị đăng xuất → không tính nguồn lỗi, báo chủ bot 1 lần; Termii "đăng nhập x content" mở lại cửa sổ đăng nhập.
   - Duyệt sẵn theo tên @ (meta `preapproved`, dùng 1 lần): @(tên thành viên).

## Chạy

Thêm `XTEAM_BOT_TOKEN=` vào `.env`, rồi `./deploy/mac_service.sh install` (dịch vụ `com.anii.xai.xteam`, log `data/logs/xteam.log`).
Test: `.venv/bin/python tests/test_xteam.py`.
