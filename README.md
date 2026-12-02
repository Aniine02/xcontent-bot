Bot tin tức X Content (bot Telegram dùng chung)

Bot quét tin crypto + tin nóng thế giới mỗi sáng, chọn 5 tin người đọc X quan tâm nhất,
rồi viết nháp bài bình luận cho thành viên duyệt. Bot không tự đăng lên X.

Đọc theo thứ tự:
- xteam/README.md        mô tả toàn bộ bot
- xteam/sources.py, scout.py   lấy tin (RSS, Google News, kênh Telegram, X)
- xteam/rank.py          chấm điểm, gom tin trùng, chọn tin hot
- xteam/ai.py            viết bài và soát bài
- xteam_bot.py           phần Telegram (nút bấm, lệnh)
- tests/test_xteam.py    bộ test

Gói này chỉ để đọc, không chạy được ngay: thiếu .env (token), database và vài module riêng
(core/buddy.py, core/db.py...) không gửi kèm.
