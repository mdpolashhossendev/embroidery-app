# AI Embroidery Digitizer

ছবি আপলোড করলে **অটোমেটিক (AI/algorithmic auto-digitizing)** পদ্ধতিতে এমব্রয়ডারি মেশিন ফাইল
(**DST, PES, JEF, EXP, VP3**) জেনারেট করে এমন একটা ফুল-স্ট্যাক ওয়েব অ্যাপ।

```
embroidery-app/
├── backend/          FastAPI + OpenCV + pyembroidery (digitizing engine + API)
│   ├── app/
│   │   ├── main.py        # API routes
│   │   └── digitizer.py   # image -> stitch pattern engine
│   ├── requirements.txt
│   └── Dockerfile
├── frontend/          কোনো বিল্ড-স্টেপ ছাড়া plain HTML/CSS/JS
│   ├── index.html
│   ├── style.css
│   └── app.js
└── docker-compose.yml  লোকাল ডেভ-এর জন্য
```

## কীভাবে কাজ করে (pipeline)

1. ছবি একটা ওয়ার্কিং রেজোলিউশনে রিসাইজ হয় (পারফরম্যান্সের জন্য)
2. **K-means color quantization** দিয়ে ছবিটাকে N-সংখ্যক থ্রেড-কালারে ভাগ করা হয়
3. প্রতিটা কালারের রিজিয়নে **boustrophedon (zig-zag) scan-line fill stitch** জেনারেট হয়
   (angle ও density কনফিগারযোগ্য)
4. লোগো/টেক্সট মোডে প্রতিটা রিজিয়নের চারপাশে একটা **running-stitch outline** যোগ হয়
5. সব স্টিচ একটা `pyembroidery` pattern-এ যোগ হয় (কালার-গ্রুপ করে, যাতে থ্রেড-চেঞ্জ কম লাগে)
   এবং শেষে DST/PES/JEF/EXP/VP3 ফাইলে এক্সপোর্ট হয়

এটা "auto-digitizing" — কমার্শিয়াল digitizing সফটওয়্যার (Wilcom, Ink/Stitch) যেভাবে কাজ করে
মূলত সেই একই ধরনের অ্যালগরিদমিক পদ্ধতি ব্যবহার করে, নিউরাল নেটওয়ার্ক-ভিত্তিক "ফটো বোঝা" AI না।

## ⚠️ গুরুত্বপূর্ণ সীমাবদ্ধতা

- **`.EMB` ফরম্যাট সাপোর্টেড না।** EMB Wilcom-এর ক্লোজড/প্রোপ্রাইটারি ফরম্যাট — এটা লেখার
  জন্য কোনো নির্ভরযোগ্য ওপেন লাইব্রেরি নেই। এর বদলে **DST** ব্যবহার করুন — এটা প্রায় সব
  এমব্রয়ডারি মেশিন এবং সফটওয়্যার সাপোর্ট করে (industry-standard)।
- জটিল ফটোগ্রাফের রেজাল্ট একটা "স্টিচড মোজাইক/হ্যালফটোন" স্টাইলের কাছাকাছি হবে —
  বাস্তব ফটো-রিয়ালিস্টিক এমব্রয়ডারি সবসময় প্রফেশনাল digitizer এর হাতের-টাচ লাগে।
- বড়/জটিল ছবিতে স্টিচ-কাউন্ট অনেক বেশি হতে পারে — তাই মেশিনে রান করার আগে ফাইলটা
  একবার ভিউয়ার সফটওয়্যারে (যেমন Ink/Stitch, Embird) চেক করে নেওয়া ভালো।

## লোকালি চালানো

```bash
# Backend
cd backend
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000

# Frontend (আরেকটা টার্মিনালে)
cd frontend
python3 -m http.server 8080
# ব্রাউজারে http://localhost:8080 খুলুন
```

অথবা Docker দিয়ে একসাথে দুটোই:

```bash
docker compose up --build
# frontend: http://localhost:8080
# backend:  http://localhost:8000
```

ফ্রন্টএন্ড প্রথমবার খোলার পর নিচে "পরিবর্তন করুন" লিংকে ক্লিক করে backend URL সেট করুন
(ডিফল্ট `http://localhost:8000`)।

## প্রোডাকশনে ডিপ্লয় করা

**Backend** (Docker-সাপোর্টেড যেকোনো জায়গায়):
- Railway / Render / Fly.io — `backend/Dockerfile` ব্যবহার করে সরাসরি ডিপ্লয় করুন
- ডিপ্লয়ের পর `main.py`-এর `allow_origins=["*"]` বদলে আপনার আসল frontend ডোমেইন বসান

**Frontend** (static host):
- Netlify / Vercel / GitHub Pages / Cloudflare Pages — শুধু `frontend/` ফোল্ডারটা আপলোড করুন
- ওয়েবসাইট খুলে backend URL সেট করে দিন (localStorage-এ সেভ থাকবে)

## API

`POST /api/convert` (multipart/form-data)

| ফিল্ড | মান | বর্ণনা |
|---|---|---|
| `file` | image file | required |
| `format` | dst/pes/jef/exp/vp3 | ডিফল্ট dst |
| `mode` | logo/photo/both | স্টিচিং স্ট্র্যাটেজি |
| `width_mm` | 20–300 | ডিজাইনের প্রস্থ (mm) |
| `n_colors` | 2–16 | থ্রেড কালার সংখ্যা |
| `density_mm` | 0.2–1.2 | ফিল-লাইন স্পেসিং |
| `angle_deg` | 0–179 | ফিল-স্টিচ অ্যাঙ্গেল |

রেসপন্স JSON-এ base64-encoded ফাইল, base64 PNG প্রিভিউ, স্টিচ-কাউন্ট ও ব্যবহৃত রঙ থাকে।

## পরবর্তী উন্নতির সুযোগ (roadmap)

- Satin-stitch mode (পাতলা টেক্সট/বর্ডারের জন্য) যোগ করা
- আপলোড হওয়া ছবির জন্য background removal (rembg) অপশন
- জব-কিউ (Celery/Redis) যোগ করা বড় ছবির জন্য যাতে রিকোয়েস্ট ব্লক না করে
- ইউজার অ্যাকাউন্ট + ডিজাইন হিস্টোরি সেভ করার জন্য ডাটাবেজ
