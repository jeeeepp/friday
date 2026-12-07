# บันทึกการวิจัย — ท่า "4 ทีรวย"

อัปเดต 2026-12-07 · ข้อมูล: OKX BTC/ETH/SOL-USDT-SWAP จากโฟลเดอร์ srisiam (ถึง 2026-10-03)

## 1. ถอดกฎจากชีท backtest มือ (แท็บ 2, 3)
เทียบ entry/SL/TP ในชีทกับราคาจริง ได้ว่า:
- **TF ≈ 15m** — bot บน 15m เจอ setup ตรงกับชีท 43/81 ไม้ (ถ้าเลื่อนวันที่ ±7 วันจะตรงโดยบังเอิญแค่ 4–8 ไม้)
- **Entry** fib 0.618 (แท็บ 2) / 0.786 (แท็บ 3) · **SL ≈ fib 1.1** (เลย A ไปนิด) · **TP เดียว = B + 1.0·leg**
- ค่าเหล่านี้คือ default ใน `config.yaml` ตอนนี้

## 2. ผลในชีท vs ราคาจริง (`scripts/verify_manual.py`)
นับ fill เฉพาะหลังราคาทำขา A→B ครบแล้ว (ประมาณจาก entry/SL ในชีท)

| | ชีทบันทึก | ราคาจริง | avg R (ก่อนค่าธรรมเนียม) |
|---|---|---|---|
| แท็บ 2 (entry 61.8) | win 55% | win 32% (81 ไม้) | +0.48 |
| แท็บ 3 (entry 78.6) | win 52% | win 24% (74 ไม้) | +0.64 |

ชีทบันทึก win สูงเกินจริง (มี ~20 ไม้ที่ชีทบอก win แต่ราคาจริงชน SL ก่อน) แต่ยังบวกเพราะ RR สูง
t-stat ประมาณ 1.8 — ยังไม่ถึงระดับมีนัยสำคัญ และการเลือก setup ย้อนหลังด้วยตามีโอกาส hindsight bias

## 3. กฎแบบอัตโนมัติ (bot เลือกทุก setup)
BTC 15m กฎตามชีท: IS 2020–24 **-0.27R** (868 ไม้), OOS 2025+ **-0.20R** (328 ไม้) หลังค่าธรรมเนียม
ในช่วงเวลาเดียวกัน ไม้ที่ตรงกับชีท **+0.51R** (32 ไม้) vs ไม้อื่น **-0.33R** (647 ไม้)
→ **edge มาจากการเลือก setup ของคน ไม่ใช่จากกฎ 4 ข้อ**

feature ณ ตอนเข้า ที่ไม้ในชีทต่างจากไม้อื่น: ราคาห่าง EMA800/เทรนด์ 4h มากกว่า (กลับตัวหลังวิ่งยืด), volume ต่ำกว่า
แต่พอแบ่ง bucket แล้วไม่ได้เป็น monotonic ชัดเจน

## 4. Parameter tuning (`scripts/tune.py`)
random search เลือกจาก IS ของ BTC+ETH (score = min avg R ของสองตัว) แล้วทดสอบ holdout (BTC/ETH 2025+, SOL ทั้งหมด)
- รอบ 1: 500 config (TF, pivot, entry, SL, TP, RSI zone, divergence strength, ATR leg, trend EMA, windows)
- รอบ 2: 500 config + ขนาด leg ขั้นต่ำ/สูงสุด
- **ไม่มี config ไหนผ่าน holdout ครบ 3 ตัว** — top ของ IS ส่วนใหญ่ติดลบใน holdout โดยเฉพาะ SOL = overfit

## 4.1 Filter จาก feature ตอนเข้า (`scripts/test_filters.py`, `scripts/test_h4.py`)
- "ราคายืดห่าง EMA800 / สวนเทรนด์ 4h" (ลักษณะของไม้ในชีท) → **แย่ลง** ทั้ง BTC/ETH/SOL
- "ตามเทรนด์ 4h" ดูดีมากในรอบแรก แต่เป็นเพราะ **บั๊ก look-ahead** ใน feature 4h (resample label ซ้าย)
  แก้แล้ว (`features.py`, มี brute-force check) ผลหายไปใน BTC/ETH เหลือแค่ SOL ไม่สม่ำเสมอ → ไม่ใช้
- บทเรียน: feature จาก timeframe ใหญ่ต้องใช้เฉพาะแท่งที่ปิดแล้ว ไม่งั้นผล backtest ดีเกินจริง

## 4.2 Timeframe ใหญ่ (`scripts/tf_compare.py`, `scripts/pooled.py`)
กฎตามชีท ต่อเหรียญ (BTC/ETH/SOL): TF ใหญ่ค่าธรรมเนียมกิน R น้อยลง (15m ~0.1R → 4h ~0.05R)
แต่ **gross R (ก่อนค่าธรรมเนียม) ยังราว 0 หรือติดลบ** และ 4h/1D มีเทรดน้อยเกินสรุปต่อเหรียญ

จึงรวม 25 เหรียญ (BTC ETH SOL + 22 alt จาก OKX) แล้วไล่ grid 36 config เลือกจาก IS (<2025):

| TF | IS-best (n) | IS avg R (t) | OOS avg R | อันดับใน OOS | ค่ากลาง OOS ทุก config |
|---|---|---|---|---|---|
| 4h | pivot 3, entry 0.618, SL 1.0, TP B+1.618L (930) | +0.035 (0.43) | -0.087 | 20/36 | -0.081 |
| 1D | pivot 3, entry 0.786, SL 1.1, TP B+1.0L (125) | +0.232 (0.98) | -0.329 | 19/36 | -0.326 |

→ TF ใหญ่ก็ไม่มี edge: ตัวที่ดีที่สุดใน IS ไม่ดีกว่าค่าเฉลี่ยใน OOS (= เลือกแบบสุ่ม)

## 5. ข้อสรุปและขั้นต่อไป
1. ห้ามใช้กฎแบบอัตโนมัติกับเงินจริง — ไม่มี edge หลังค่าธรรมเนียม
2. ถ้าจะพิสูจน์ว่าการเลือก setup ของคนมี edge จริง ต้องตัด hindsight ออก:
   ให้คนติดป้าย take/skip บน setup ที่ bot เจอ **โดยไม่เห็นอนาคต** แล้วค่อยวัดผล:
   `python scripts/make_label_page.py` → เปิด `results/label_BTC-USDT-SWAP.html` (กด T/S) → Export CSV →
   `python scripts/score_labels.py labels.csv results/label_BTC-USDT-SWAP_key.csv`
3. ถ้าป้ายแบบ blind ยังให้ R บวก → ใช้ระบบแบบ semi-auto: bot แจ้ง setup → คนกดยืนยัน → ส่งออเดอร์ OKX
   และใช้ป้ายเหล่านั้นหา filter ที่ทำเป็นกฎได้

## ทำซ้ำ
```bash
# ดาวน์โหลดแท็บ backtest จากชีท
for g in 485437743 435172807; do curl -sL "https://docs.google.com/spreadsheets/d/15LeoAG2E2lyJgCXIeXFW6VNTGPWdDH-XjMh3Ep5Ebxo/export?format=csv&gid=$g" > data/manual_$g.csv; done
.venv/bin/python scripts/verify_manual.py data/manual_485437743.csv 0.618
.venv/bin/python scripts/match_manual.py
.venv/bin/python scripts/run_backtest.py --inst BTC-USDT-SWAP
.venv/bin/python scripts/tune.py --n 500 --top 10 [--space results/space_r2.json --tag _r2]
```
