# friday — ระบบเทรด "4 ทีรวย" (Reversal) บน OKX

ท่าเทรดกลับตัว 4 ขั้น แปลงเป็นกฎที่โค้ดตรวจได้ ใช้ signal logic ชุดเดียวทั้ง backtest และ bot บน OKX Demo

1. **RSI Divergence** — pivot low 2 จุด (ห่าง 5–60 แท่ง) ราคาทำ lower low แต่ RSI(14) ทำ higher low
2. **CHoCH** — แท่งปิดเหนือ lower high ตัวสุดท้ายระหว่าง L1–L2 (ภายใน 30 แท่ง)
3. **Retest Fibo 61.8%** ของ leg A (L2) → B (high หลัง CHoCH) → limit entry
4. **TP** Fibo extension 100% (ปิด 50% + เลื่อน SL เป็นทุน) และ 161.8%; **SL** ที่ 78.6% หรือ 100%

ฝั่ง short คือภาพสะท้อนของ long ทุกขั้น  ตั้งค่าทั้งหมดอยู่ใน `config.yaml`

## ติดตั้ง
```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
cp .env.example .env   # ใส่ API key จากโหมด Demo Trading ของ OKX (Read + Trade, ห้ามเปิด Withdraw)
```

## ใช้งาน
```bash
.venv/bin/python -m pytest                          # unit tests
.venv/bin/python scripts/run_backtest.py            # backtest (ดึงข้อมูล OKX อัตโนมัติ, cache ใน data/)
.venv/bin/python scripts/check_okx.py               # ทดสอบ key demo: balance + วาง/ยกเลิกออเดอร์
PYTHONPATH=src .venv/bin/python -m fri.live --dry-run   # ดู signal สด ไม่ส่งออเดอร์ (ไม่ต้องใช้ key)
PYTHONPATH=src .venv/bin/python -m fri.live             # รัน bot บน OKX Demo
```
bot บังคับใช้ demo (`set_sandbox_mode`) — `OKX_DEMO=0` จะถูกปฏิเสธ
state อยู่ใน `state/live_state.json`, ทุก event บันทึกใน `state/journal.db`

## โครงสร้าง
| ไฟล์ | หน้าที่ |
|---|---|
| `src/fri/strategy.py` | state machine IDLE → DIVERGENCE → CHOCH → spec ของ limit order (ใช้ร่วม backtest/live) |
| `src/fri/indicators.py` | RSI (Wilder, incremental), fractal pivot (ยืนยันหลัง N แท่ง ไม่มี look-ahead) |
| `src/fri/backtest.py` | จำลองทีละแท่ง: maker/taker fee, slippage, funding; แท่งเดียวโดน SL+TP นับเป็น SL |
| `src/fri/risk.py` | ขนาดไม้เสี่ยง 1%/ไม้, จำกัด leverage 3x, หยุดเมื่อขาดทุนรายวันเกิน 3% |
| `src/fri/broker_okx.py` | ccxt OKX demo: limit entry ที่ผูก SL, TP แบบ reduce-only, SL เป็นทุน |
| `src/fri/live.py` | loop รอแท่งปิด → strategy → ปรับออเดอร์; sync fill / TP1 / ปิด position |

## Tuning
ข้อมูล candle อ่านจาก `/mnt/c/Users/ziwak/Documents/srisiam/data/clean/okx/candles` (`fri.data.load_local`)
```bash
.venv/bin/python scripts/run_backtest.py --inst BTC-USDT-SWAP        # backtest ค่าใน config.yaml
.venv/bin/python scripts/tune.py --n 500 --top 10                    # random search IS → holdout
.venv/bin/python scripts/tune.py --space my_space.json --tag _x      # override ช่วงค่าบาง param
```
ผลลัพธ์อยู่ใน `results/` (ไม่ commit) · ผลการวิจัยทั้งหมดดู [docs/RESEARCH.md](docs/RESEARCH.md)

## สถานะ
**กฎ 4 ข้อแบบอัตโนมัติยังไม่มี edge** (BTC 15m: -0.27R IS, -0.20R OOS หลังค่าธรรมเนียม; tuning 1,000 config ไม่ผ่าน holdout)
แต่ setup ที่คนเลือกในชีท backtest ให้ผลดีกว่าชัดเจน (+0.51R vs -0.33R) — ดูรายละเอียดและขั้นต่อไปใน docs/RESEARCH.md
ระบบนี้เพื่อทดสอบ/ศึกษา ไม่ใช่คำแนะนำการลงทุน
