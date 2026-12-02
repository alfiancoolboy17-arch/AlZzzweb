import os
import sqlite3
import json
import csv
import io
import random
from functools import wraps
from datetime import date, datetime
from flask import Flask, g, request, redirect, url_for, session, flash, render_template_string, get_flashed_messages, send_from_directory, Response
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# --- PENGATURAN OTOMATIS DATABASE ---
if os.environ.get("DATABASE_PATH"):
    DB_PATH = os.environ.get("DATABASE_PATH")
elif os.path.exists("/data"):
    DB_PATH = "/data/alzzz_baru.db"
else:
    DB_PATH = os.path.join(BASE_DIR, "alzzz.db")
# ------------------------------------

UPLOAD_DIR = os.path.join(BASE_DIR, "static_uploads")
os.makedirs(UPLOAD_DIR, exist_ok=True)

app = Flask(__name__)
app.secret_key = os.environ.get("ALZZZ_SECRET", "Admin1701")

app.config["MAX_CONTENT_LENGTH"] = 2 * 1024 * 1024
ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "webp"}

# --- KUMPULAN KUTIPAN TOKOH EKONOMI & INVESTOR DUNIA ---
ECONOMIST_QUOTES = [
    ("Jangan menabung apa yang tersisa setelah belanja, tetapi belanjakan apa yang tersisa setelah menabung.", "Warren Buffett"),
    ("Pasar dapat tetap tidak rasional lebih lama daripada kemampuanmu untuk tetap bertahan.", "John Maynard Keynes"),
    ("Bukan dari kemurahan hati tukang daging atau pembuat roti kita mengharapkan makan malam, melainkan dari perhatian mereka terhadap kepentingan diri sendiri.", "Adam Smith"),
    ("Investor cerdas adalah seorang realis yang menjual kepada para optimis dan membeli dari para pesimis.", "Benjamin Graham"),
    ("Rasa sakit ditambah refleksi sama dengan kemajuan.", "Ray Dalio"),
    ("Tidak ada yang namanya makan siang gratis.", "Milton Friedman"),
    ("Ketahui apa yang kamu miliki, dan ketahui mengapa kamu memilikinya.", "Peter Lynch"),
    ("Harga adalah apa yang kamu bayar, nilai adalah apa yang kamu dapatkan.", "Warren Buffett"),
    ("Risiko datang dari ketidaktahuan atas apa yang sedang kamu lakukan.", "Warren Buffett"),
    ("Inflasi adalah bentuk perpajakan tanpa undang-undang.", "Milton Friedman"),
    ("Kesuksesan investasi tidak diukur dari seberapa sering kamu benar, melainkan seberapa banyak uang yang kamu hasilkan saat benar dan seberapa sedikit kehilangan saat salah.", "George Soros"),
    ("Waktu adalah sahabat bagi bisnis yang luar biasa, dan musuh bagi bisnis yang biasa-biasa saja.", "Warren Buffett")
]

def get_random_quote():
    quote, author = random.choice(ECONOMIST_QUOTES)
    return f'"{quote}" — {author}'

def db():
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
    return g.db

@app.teardown_appcontext
def close_db(_error):
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()

def init_db():
    conn = sqlite3.connect(DB_PATH)
    conn.execute("""CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT UNIQUE NOT NULL,
        password_hash TEXT NOT NULL,
        role TEXT NOT NULL DEFAULT 'member',
        display_name TEXT NOT NULL,
        photo TEXT,
        bio TEXT
    )""")
    conn.execute("""CREATE TABLE IF NOT EXISTS transactions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        kind TEXT NOT NULL,
        category TEXT NOT NULL,
        amount REAL NOT NULL,
        description TEXT,
        evaluation TEXT,
        entry_date TEXT NOT NULL,
        FOREIGN KEY(user_id) REFERENCES users(id)
    )""")
    conn.execute("""CREATE TABLE IF NOT EXISTS journal (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        symbol TEXT NOT NULL,
        plan TEXT,
        result TEXT,
        notes TEXT,
        evaluation TEXT,
        entry_date TEXT NOT NULL,
        FOREIGN KEY(user_id) REFERENCES users(id)
    )""")

    # --- TABEL BARU UNTUK FITUR BISNIS ---
    conn.execute("""CREATE TABLE IF NOT EXISTS business_profiles (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER UNIQUE NOT NULL,
        business_name TEXT NOT NULL DEFAULT 'Usaha Saya',
        initial_capital REAL NOT NULL DEFAULT 0,
        FOREIGN KEY(user_id) REFERENCES users(id)
    )""")
    conn.execute("""CREATE TABLE IF NOT EXISTS business_transactions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        kind TEXT NOT NULL,
        amount REAL NOT NULL,
        employee_name TEXT,
        description TEXT,
        entry_date TEXT NOT NULL,
        FOREIGN KEY(user_id) REFERENCES users(id)
    )""")

    # Migrasi kolom otomatis untuk database lama
    for alter_sql in [
        "ALTER TABLE users ADD COLUMN bio TEXT",
        "ALTER TABLE transactions ADD COLUMN evaluation TEXT",
        "ALTER TABLE journal ADD COLUMN evaluation TEXT"
    ]:
        try:
            conn.execute(alter_sql)
        except sqlite3.OperationalError:
            pass

    try:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM users WHERE username = ?", ("AlZzz",))
        if not cursor.fetchone():
            hashed_pw = generate_password_hash("Alfian170103")
            conn.execute("INSERT INTO users (username, password_hash, role, display_name) VALUES (?, ?, ?, ?)",
                         ("AlZzz", hashed_pw, "admin", "AlZzz"))
    except Exception:
        pass

    conn.commit()
    conn.close()

init_db()

def current_user():
    if "user_id" not in session:
        return None
    return db().execute("SELECT * FROM users WHERE id=?", (session["user_id"],)).fetchone()

def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not current_user():
            return redirect(url_for("login"))
        return fn(*args, **kwargs)
    return wrapper

def admin_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        user = current_user()
        if not user:
            return redirect(url_for("login"))
        if user["role"] != "admin":
            flash("Halaman ini khusus admin.")
            return redirect(url_for("dashboard"))
        return fn(*args, **kwargs)
    return wrapper

def auto_evaluate_trading(plan, result, notes):
    plan = plan or ""
    result = result or ""
    notes = notes or ""
    score = 0
    feedback = []
    if len(plan) < 10:
        feedback.append("Rencana trading terlalu singkat.")
    else:
        score += 20
    result_lower = result.lower()
    if "profit" in result_lower or "tp" in result_lower:
        score += 40
        feedback.append("Hasil positif, pertahankan!")
    elif "loss" in result_lower or "sl" in result_lower:
        score += 20
        feedback.append("Kerugian terjadi, evaluasi SL-mu.")
    if len(notes) > 20:
        score += 20
        feedback.append("Catatan analisis cukup detail.")
    else:
        feedback.append("Catatan evaluasi kurang mendalam.")
    if score >= 60:
        verdict = "SANGAT BAIK: Eksekusi terukur."
    elif score >= 30:
        verdict = "CUKUP BAIK: Perlu perbaikan kedisiplinan."
    else:
        verdict = "PERLU PERBAIKAN: Terkesan emosional."
    return f"{verdict} {' '.join(feedback)} 💡 {get_random_quote()}"

def auto_evaluate_finance(kind, category, amount, description):
    amount = float(amount)
    cat_lower = (category or "").lower()
    if kind == "Pengeluaran":
        if amount > 1000000:
            msg = "🚨 Pengeluaran sangat besar! Pastikan ini benar-benar kebutuhan mendesak."
        elif "makan" in cat_lower or "minum" in cat_lower or "jajan" in cat_lower:
            msg = "🍔 Pengeluaran konsumsi tercatat. Jaga rasio jajan agar tabungan tetap aman."
        elif "belanja" in cat_lower or "shopping" in cat_lower:
            msg = "🛍️ Pengeluaran belanja tercatat. Pastikan sesuai prioritas anggaran."
        else:
            msg = "📉 Pengeluaran tercatat. Evaluasi manfaat jangka panjangnya."
    else:
        if amount > 5000000:
            msg = "💰 Pemasukan besar! Segera alokasikan sebagian besar ke tabungan/investasi."
        else:
            msg = "📈 Pemasukan bagus. Sisihkan minimal 10–20% untuk dana darurat."
    return f"{msg} 💡 {get_random_quote()}"

TEMPLATE = r"""
<!doctype html><html lang="id"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{{ title }} • AlZzz Web</title>
<script src="https://cdn.jsdelivr.net/npm/chart.js"></script>
<style>
:root{--bg:#080b18;--panel:#11182b;--line:#243454;--cyan:#42e8ff;--pink:#ff4fd8;--text:#eaf3ff;--muted:#9aabc5}

*, *::before, *::after { box-sizing: border-box; }

html, body {
    margin: 0; padding: 0; width: 100%; min-height: 100vh;
    background: radial-gradient(circle at top,#142444 0,#080b18 48%);
    color: var(--text); font: 15px Arial,sans-serif; overflow-x: hidden;
}

#bg-graph { position: fixed; top: 0; left: 0; width: 100%; height: 100%; z-index: 1; pointer-events: none; }

header {
    position: relative; z-index: 50; padding: 15px 5%;
    border-bottom: 1px solid var(--line); display: flex; justify-content: space-between; align-items: center;
    background: #080b18;
}

main {
    position: relative; z-index: 10; max-width: 1100px; margin: 0 auto;
    padding: 28px 16px; width: 100%;
}

.panel, .stat {
    background: #11182b; border: 2px solid var(--line); border-radius: 14px; padding: 18px;
    margin-bottom: 16px; position: relative; z-index: 20;
    animation: neon-glow 4s linear infinite; box-shadow: 0 4px 15px rgba(0,0,0,0.8);
}

.menu-dropdown {
    display: none; position: absolute; top: 60px; left: 5%;
    background: #11182b; border: 1px solid var(--line); border-radius: 10px;
    padding: 10px; z-index: 999; box-shadow: 0 10px 30px rgba(0,0,0,0.9); min-width: 220px;
}

@keyframes neon-glow {
    0%, 100% { box-shadow: 0 0 10px #42e8ff, inset 0 0 5px #42e8ff; border-color: #42e8ff; }
    25% { box-shadow: 0 0 10px #ff4fd8, inset 0 0 5px #ff4fd8; border-color: #ff4fd8; }
    50% { box-shadow: 0 0 10px #00ff88, inset 0 0 5px #00ff88; border-color: #00ff88; }
    75% { box-shadow: 0 0 10px #ffeb3b, inset 0 0 5px #ffeb3b; border-color: #ffeb3b; }
}

.header-left { display: flex; align-items: center; gap: 12px; }
.header-right { display: flex; align-items: center; gap: 10px; }
.logo{font-weight:800;letter-spacing:2px;color:var(--cyan);text-shadow:0 0 12px #42e8ff66}
.hamburger{cursor:pointer;font-size:24px;color:var(--cyan);user-select:none}
.menu-dropdown a{display:block;padding:10px;color:var(--text);text-decoration:none;border-radius:8px}
.menu-dropdown a:hover{background:#243454;color:var(--cyan)}

h1,h2{margin-top:0}h1{font-size:25px}h2{font-size:19px;color:var(--cyan)}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:14px; width: 100%;}
.stat small{color:var(--muted)}.stat strong{display:block;font-size:23px;margin-top:8px}

input,select,textarea,button{
    font:inherit; border-radius:9px; padding:11px; width:100%;
    margin:6px 0; background:#0a1020; color:var(--text); border:1px solid #344665;
    display: block;
}
textarea{min-height:85px}
button{
    background:linear-gradient(90deg,#087e9a,#673b91); border:0; font-weight:bold; cursor:pointer;
}
button:hover{filter:brightness(1.2)}

label{display:block;color:var(--muted);margin-top:8px}
.row{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:10px}

.table-responsive { width: 100%; overflow-x: auto; }
table{width:100%;border-collapse:collapse;}
td,th{text-align:left;padding:10px;border-bottom:1px solid var(--line);font-size: 14px; vertical-align: top;}
th{color:var(--cyan); white-space:nowrap;}
.eval-cell{min-width: 260px; max-width: 360px; white-space: normal; line-height: 1.45; color: #d8f3ff; background: rgba(66, 232, 255, 0.05); border-radius: 6px;}

.msg{padding:10px;background:#17334a;border-radius:8px;margin-bottom:12px; width: 100%; box-sizing: border-box;}.muted{color:var(--muted)}

.avatar{width:90px;height:90px;object-fit:cover;border-radius:50%;border:3px solid var(--cyan); background: #0a1020;}

.music-btn {background: var(--pink); color: white; border: none; padding: 5px 10px; border-radius: 20px; cursor: pointer; font-size: 12px; font-weight: bold; box-shadow: 0 0 10px var(--pink); width: auto; margin: 0;}

.btn-edit { background: #f39c12; color: white; padding: 6px 10px; border-radius: 5px; text-decoration: none; font-size: 12px; display:inline-block; margin-right: 5px; width: auto;}
.btn-delete { background: #e74c3c; color: white; padding: 6px 10px; border-radius: 5px; text-decoration: none; font-size: 12px; display:inline-block; width: auto;}
.btn-reset { background: linear-gradient(90deg, #b71c1c, #e53935); color: white; padding: 9px 15px; border-radius: 8px; text-decoration: none; font-weight: bold; display:inline-block; width: auto; border: 1px solid #ff7961; cursor: pointer; font-size: 13px; margin: 0;}
.btn-add { background: #00ff88; color: #000; padding: 10px 15px; border-radius: 5px; text-decoration: none; font-weight: bold; display:inline-block; width: auto; margin-bottom: 15px;}
.btn-excel { background: #1D6F42; color: white; padding: 9px 15px; border-radius: 8px; text-decoration: none; font-weight: bold; display:inline-block; width: auto; border: none; cursor: pointer; font-size: 13px;}

.quote-box {
    background: linear-gradient(135deg, rgba(66,232,255,0.12), rgba(255,79,216,0.12));
    border-left: 4px solid var(--cyan);
    padding: 16px 20px;
    border-radius: 10px;
    margin-bottom: 18px;
}

main.auth-main {
    display: flex; flex-direction: column; justify-content: center; align-items: center;
    min-height: calc(100vh - 160px); width: 100%;
}
main.auth-main .panel { width: 100%; max-width: 340px; margin: 0 auto 16px auto; }
main.auth-main .msg { max-width: 340px; text-align: center; }

footer{text-align:center;color:var(--muted);padding:30px; position: relative; z-index: 10;}
</style></head><body>

<canvas id="bg-graph"></canvas>

<header>
  <div class="header-left">
      {% if user %}
      <div class="hamburger" onclick="var m = document.getElementById('myMenu'); m.style.display = (m.style.display === 'block') ? 'none' : 'block';">☰</div>
      <div id="myMenu" class="menu-dropdown">
          <a href="{{url_for('dashboard')}}">Dashboard Pribadi</a>
          <a href="{{url_for('profile')}}">Profil</a>
          <a href="{{url_for('transactions')}}">Keuangan Pribadi</a>
          <a href="{{url_for('journal_page')}}">Jurnal Trading</a>
          <a href="{{url_for('evaluation_page')}}">Evaluasi & Motivasi</a>
          <a href="{{url_for('bisnis_dashboard')}}" style="color:#00ff88; font-weight:bold;">💼 Bisnis & Usaha</a>

          {% if user.role=='admin' %}
          <a href="{{url_for('admin_page')}}">Admin Panel</a>
          {% endif %}

          <a href="{{url_for('logout')}}" style="color:var(--pink);">Keluar</a>
      </div>
      {% else %}
      <a href="{{url_for('login')}}" style="color:var(--cyan);text-decoration:none;">Login</a>
      {% endif %}
  </div>

  <div class="header-right">
      {% if user %}
      <button class="music-btn" onclick="togglePlay()" id="playBtn">🎵 Play DJ</button>
      {% endif %}
      <div class="logo">🤑 ALZZZ WEB</div>
  </div>
</header>

<main{% if is_auth %} class="auth-main"{% endif %}>{% for m in get_flashed_messages() %}<div class="msg">{{m}}</div>{% endfor %}{{ body|safe }}</main>

<footer>AlZzz Web • Catat dan evaluasi keuangan dengan bijak</footer>

{% if user %}
<div id="yt-player" style="display:none;"></div>
<script src="https://www.youtube.com/iframe_api"></script>
<script>
    const canvas = document.getElementById('bg-graph');
    const ctx = canvas.getContext('2d');
    let width, height, time = 0;
    const coins = [];
    function resize() { width = canvas.width = window.innerWidth; height = canvas.height = window.innerHeight; }
    window.addEventListener('resize', resize); resize();
    for (let i = 0; i < 30; i++) { coins.push({ x: Math.random() * window.innerWidth, y: Math.random() * window.innerHeight, speed: 1 + Math.random() * 2, size: 20 + Math.random() * 30, opacity: 0.1 + Math.random() * 0.3 }); }
    function draw() {
        ctx.clearRect(0, 0, width, height); time += 0.02;
        const colors = ['rgba(66, 232, 255,', 'rgba(255, 79, 216,'];
        for(let j=0; j<2; j++) {
            ctx.beginPath(); ctx.strokeStyle = colors[j] + ' 0.3)'; ctx.lineWidth = 2;
            let points = [];
            for(let x=0; x <= width; x+=10) {
                let y = height/2 + Math.sin((x * 0.005) + time + j) * 100 + Math.cos((x * 0.01) + (time * 1.5) + j) * 50;
                points.push({x: x, y: y});
            }
            points.forEach((p, i) => { if(i===0) ctx.moveTo(p.x, p.y); else ctx.lineTo(p.x, p.y); });
            ctx.stroke(); ctx.lineTo(width, height); ctx.lineTo(0, height); ctx.closePath();
            let gradient = ctx.createLinearGradient(0, 0, 0, height);
            gradient.addColorStop(0, colors[j] + ' 0.1)'); gradient.addColorStop(1, colors[j] + ' 0)');
            ctx.fillStyle = gradient; ctx.fill();
        }
        coins.forEach(c => {
            ctx.font = "bold " + c.size + "px Arial"; ctx.fillStyle = `rgba(247, 147, 26, ${c.opacity})`;
            ctx.textAlign = "center"; ctx.fillText("₿", c.x, c.y);
            c.y -= c.speed; if (c.y < -50) { c.y = height + 50; c.x = Math.random() * width; }
        });
        requestAnimationFrame(draw);
    }
    draw();

    var player, isPlaying = localStorage.getItem('musicPlaying') === 'true';
    function onYouTubeIframeAPIReady() {
        var btn = document.getElementById("playBtn");
        if(btn) btn.innerHTML = isPlaying ? "⏸️ Pause DJ" : "🎵 Play DJ";
        player = new YT.Player('yt-player', { height: '0', width: '0', videoId: 'sQn6XwEG13Q', playerVars: { 'autoplay': 0, 'loop': 1, 'playlist': 'sQn6XwEG13Q' }, events: { 'onReady': (event) => { if (isPlaying) { let time = parseFloat(localStorage.getItem('musicTime') || '0'); event.target.seekTo(time); event.target.playVideo(); } } } });
    }
    function togglePlay() {
        if (!player) return;
        if (isPlaying) { player.pauseVideo(); isPlaying = false; localStorage.setItem('musicPlaying', 'false'); document.getElementById('playBtn').innerHTML = "🎵 Play DJ"; }
        else { player.playVideo(); isPlaying = true; localStorage.setItem('musicPlaying', 'true'); document.getElementById('playBtn').innerHTML = "⏸️ Pause DJ"; }
    }
    document.body.addEventListener('click', function() { if (isPlaying && player && player.getPlayerState && player.getPlayerState() !== 1) { player.playVideo(); } });
    setInterval(() => { if (isPlaying && player && player.getCurrentTime) { localStorage.setItem('musicTime', player.getCurrentTime()); } }, 1000);
</script>
{% endif %}

</body></html>
"""

def page(title, body, **context):
    u = current_user()
    return render_template_string(TEMPLATE, title=title, body=render_template_string(body, **context), user=u, is_auth=(u is None))

@app.route("/")
def home():
    return redirect(url_for("dashboard") if current_user() else url_for("setup" if db().execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0 else "login"))

@app.route("/setup", methods=["GET", "POST"])
def setup():
    if db().execute("SELECT COUNT(*) FROM users").fetchone()[0] > 0:
        return redirect(url_for("login"))
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        display = request.form.get("display_name", "").strip() or username
        password = request.form.get("password", "")
        if len(username) < 3 or len(password) < 12:
            flash("Username min 3 karakter, password min 12 karakter.")
        else:
            db().execute("INSERT INTO users(username,password_hash,role,display_name) VALUES(?,?,?,?)", (username, generate_password_hash(password), "admin", display))
            db().commit()
            flash("Admin berhasil dibuat. Silakan login.")
            return redirect(url_for("login"))

    body = """<div class="panel"><h1 style="text-align:center;">Pengaturan Awal</h1><p class="muted" style="text-align:center;">Buat akun admin pertama.</p>
    <form method="post"><label>Username admin</label><input name="username" required minlength="3">
    <label>Nama tampilan</label><input name="display_name">
    <label>Kata sandi (minimal 12 karakter)</label><input type="password" name="password" required minlength="12">
    <button>Buat admin</button></form></div>"""
    return page("Setup", body)

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        user = db().execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()
        if user and check_password_hash(user["password_hash"], request.form.get("password", "")):
            session.clear()
            session["user_id"] = user["id"]
            session["just_logged_in"] = True
            return redirect(url_for("dashboard"))
        flash("Username atau kata sandi tidak cocok.")

    body = """<div class="panel"><h1 style="text-align:center;">LOGIN</h1>
    <form method="post"><label>Username</label><input name="username" required>
    <label>Kata sandi</label><input type="password" name="password" required>
    <button>Masuk</button></form>
    <p style="text-align:center; margin-top:15px; font-size:12px;">Belum punya akun? <a href="{{url_for('register')}}" style="color:var(--cyan); text-decoration:none;">Daftar di sini</a></p>
    </div>"""
    return page("Login", body)

@app.route("/register", methods=["GET", "POST"])
def register():
    if current_user():
        return redirect(url_for("dashboard"))
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        display = request.form.get("display_name", "").strip() or username
        password = request.form.get("password", "")
        if len(username) < 3 or len(password) < 12:
            flash("Username min 3 karakter, password min 12 karakter.")
        else:
            try:
                db().execute("INSERT INTO users(username,password_hash,role,display_name) VALUES(?,?,?,?)", (username, generate_password_hash(password), "member", display))
                db().commit()
                flash("Pendaftaran berhasil! Silakan login.")
                return redirect(url_for("login"))
            except sqlite3.IntegrityError:
                flash("Username sudah digunakan.")

    body = """<div class="panel"><h1 style="text-align:center;">DAFTAR AKUN</h1>
    <p class="muted" style="text-align:center; font-size:12px;">Buat akun untuk mulai mencatat keuanganmu.</p>
    <form method="post">
        <label>Username</label><input name="username" required minlength="3">
        <label>Nama Tampilan (Opsional)</label><input name="display_name">
        <label>Kata sandi (minimal 12 karakter)</label><input type="password" name="password" required minlength="12">
        <button>Daftar Sekarang</button>
    </form></div>"""
    return page("Register", body)

@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))

# ================= RESET SALDO PRIBADI (UNTUK SEMUA MEMBER) =================
@app.route("/reset-balance", methods=["POST"])
@login_required
def reset_balance():
    user = current_user()
    db().execute("DELETE FROM transactions WHERE user_id=?", (user["id"],))
    db().commit()
    flash("✅ Saldo dan riwayat transaksi pribadimu berhasil di-reset ke Rp 0!")
    return redirect(request.referrer or url_for("dashboard"))

@app.route("/dashboard")
@login_required
def dashboard():
    user = current_user()
    txs = db().execute("SELECT kind, amount, entry_date FROM transactions WHERE user_id=? ORDER BY entry_date ASC, id ASC", (user["id"],)).fetchall()
    chart_labels = []
    chart_data = []
    current_balance = 0
    total_income = 0
    total_expense = 0

    if not txs:
        chart_labels = ['Belum Ada Data']
        chart_data = [0]
    else:
        for t in txs:
            if t["kind"] == "Pemasukan":
                current_balance += t["amount"]
                total_income += t["amount"]
            else:
                current_balance -= t["amount"]
                total_expense += t["amount"]
            chart_labels.append(t["entry_date"])
            chart_data.append(current_balance)

    chart_labels_json = json.dumps(chart_labels)
    chart_data_json = json.dumps(chart_data)
    quote_today, author_today = random.choice(ECONOMIST_QUOTES)

    body = f"""
    <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:10px; margin-bottom:10px;">
        <div>
            <h1 style="margin-bottom:4px;">Dashboard Pribadi</h1>
            <p class="muted" style="margin:0;">Selamat datang kembali, <strong>{user['display_name']}</strong> ({user['role'].upper()})!</p>
        </div>
        <form method="post" action="{url_for('reset_balance')}" style="width:auto; margin:0;" onsubmit="return confirm('Yakin ingin mereset saldo menjadi Rp 0? Semua riwayat transaksi pribadimu akan dihapus, tetapi akunmu tetap aman.')">
            <button type="submit" class="btn-reset">🔄 Reset Saldo ke Rp 0</button>
        </form>
    </div>

    <div class="quote-box">
        <div style="font-size:14px; font-style:italic; color:#eaf3ff;">"{quote_today}"</div>
        <div style="font-size:12px; color:var(--cyan); margin-top:6px; font-weight:bold;">— {author_today}</div>
    </div>

    <div class="grid">
        <div class="stat">
            <small>Total Pemasukan</small>
            <strong style="color: #00ff88;">Rp {total_income:,.0f}</strong>
        </div>
        <div class="stat">
            <small>Total Pengeluaran</small>
            <strong style="color: #ff4f4f;">Rp {total_expense:,.0f}</strong>
        </div>
        <div class="stat">
            <small>Saldo Bersih</small>
            <strong style="color: var(--cyan);">Rp {(total_income - total_expense):,.0f}</strong>
        </div>
    </div>

    <div class="panel" style="margin-top: 20px;">
        <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom: 15px;">
            <h2 style="margin:0;">Grafik Saldo</h2>
            <a href="{url_for('evaluation_page')}" style="color:var(--cyan); font-size:12px; border:1px solid var(--cyan); padding:5px 12px; border-radius:20px; text-decoration:none;">📊 Lihat Evaluasi Lengkap</a>
        </div>
        <div style="width: 100%; height: 250px;">
            <canvas id="financeChart"></canvas>
        </div>
    </div>

    <script>
        const ctxChart = document.getElementById('financeChart').getContext('2d');
        let gradient = ctxChart.createLinearGradient(0, 0, 0, 250);
        gradient.addColorStop(0, 'rgba(0, 255, 136, 0.4)');
        gradient.addColorStop(1, 'rgba(0, 255, 136, 0.0)');

        new Chart(ctxChart, {{
            type: 'line',
            data: {{
                labels: {chart_labels_json},
                datasets: [{{
                    label: 'Total Saldo',
                    data: {chart_data_json},
                    borderColor: '#00ff88',
                    borderWidth: 3,
                    backgroundColor: gradient,
                    fill: true,
                    tension: 0.4,
                    pointRadius: 0,
                    pointHoverRadius: 6,
                    pointBackgroundColor: '#00ff88',
                    pointBorderColor: '#fff'
                }}]
            }},
            options: {{
                responsive: true,
                maintainAspectRatio: false,
                plugins: {{
                    legend: {{ display: false }},
                    tooltip: {{
                        mode: 'index', intersect: false, backgroundColor: '#11182b',
                        titleColor: '#42e8ff', bodyColor: '#eaf3ff', borderColor: '#243454', borderWidth: 1
                    }}
                }},
                scales: {{
                    x: {{ grid: {{ display: false, drawBorder: false }}, ticks: {{ color: '#9aabc5' }} }},
                    y: {{ grid: {{ color: '#243454', borderDash: [5, 5], drawBorder: false }}, ticks: {{ color: '#9aabc5' }} }}
                }},
                interaction: {{ mode: 'nearest', axis: 'x', intersect: false }}
            }}
        }});
    </script>
    """
    return page("Dashboard", body)

@app.route("/transactions", methods=["GET", "POST"])
@login_required
def transactions():
    if request.method == "POST":
        kind = request.form.get("kind")
        category = request.form.get("category")
        amount = request.form.get("amount", 0)
        description = request.form.get("description", "")
        eval_text = auto_evaluate_finance(kind, category, amount, description)

        db().execute(
            "INSERT INTO transactions (user_id, kind, category, amount, description, evaluation, entry_date) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (session["user_id"], kind, category, amount, description, eval_text, date.today().isoformat())
        )
        db().commit()
        flash("Transaksi berhasil dicatat beserta evaluasi otomatis!")
        return redirect(url_for("transactions"))

    selected_month = request.args.get("month", date.today().strftime("%Y-%m"))
    txs = db().execute(
        "SELECT * FROM transactions WHERE user_id=? AND entry_date LIKE ? ORDER BY id DESC",
        (session["user_id"], f"{selected_month}%")
    ).fetchall()

    rows = ""
    for t in txs:
        desc_display = t['description'] or "-"
        eval_display = t['evaluation']
        if not eval_display and " | " in desc_display:
            parts = desc_display.split(" | ", 1)
            desc_display, eval_display = parts[0], parts[1]
        elif not eval_display:
            eval_display = auto_evaluate_finance(t['kind'], t['category'], t['amount'], desc_display)

        color_kind = "#00ff88" if t['kind'] == "Pemasukan" else "#ff4f4f"
        rows += f"""<tr>
            <td style="white-space:nowrap;">{t['entry_date']}</td>
            <td style="color:{color_kind}; font-weight:bold; white-space:nowrap;">{t['kind']}</td>
            <td style="white-space:nowrap;">{t['category']}</td>
            <td style="white-space:nowrap;">Rp {t['amount']:,.0f}</td>
            <td style="min-width:140px;">{desc_display}</td>
            <td class="eval-cell">{eval_display}</td>
        </tr>"""

    body = f"""<div class="panel">
    <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:10px; margin-bottom:15px;">
        <h2 style="margin:0;">Catatan Keuangan Pribadi</h2>
        <form method="post" action="{url_for('reset_balance')}" style="width:auto; margin:0;" onsubmit="return confirm('Reset semua transaksi dan kembalikan saldo ke Rp 0?')">
            <button type="submit" class="btn-reset">🔄 Reset Saldo</button>
        </form>
    </div>

    <div class="row" style="align-items: end;">
        <div>
            <label>Filter Rekap Bulan:</label>
            <input type="month" value="{selected_month}" onchange="window.location.href='?month=' + this.value">
        </div>
        <div>
            <a href="/export/transactions?month={selected_month}" class="btn-excel">⬇️ Download Rekap Bulan Ini (Excel)</a>
        </div>
    </div>

    <hr style="border-color: var(--line); margin: 20px 0;">

    <h2>Tambah Transaksi Baru</h2>
    <form method="post" class="row">
        <select name="kind"><option>Pemasukan</option><option>Pengeluaran</option></select>
        <input name="category" placeholder="Kategori (cth: Makanan)" required>
        <input type="number" name="amount" placeholder="Jumlah (Rp)" required>
        <input name="description" placeholder="Keterangan">
        <button>Tambah</button>
    </form>

    <div class="table-responsive" style="margin-top:20px;">
        <table>
            <tr>
                <th>Tanggal</th>
                <th>Jenis</th>
                <th>Kategori</th>
                <th>Jumlah</th>
                <th>Keterangan</th>
                <th>Evaluasi Otomatis & Motivasi</th>
            </tr>
            {rows or '<tr><td colspan="6" class="muted" style="text-align:center;">Belum ada transaksi di bulan ini.</td></tr>'}
        </table>
    </div>
    </div>"""
    return page("Keuangan", body)

@app.route("/journal", methods=["GET", "POST"])
@login_required
def journal_page():
    if request.method == "POST":
        symbol = request.form.get("symbol")
        plan = request.form.get("plan")
        result = request.form.get("result")
        notes = request.form.get("notes")
        eval_text = auto_evaluate_trading(plan, result, notes)

        db().execute(
            "INSERT INTO journal (user_id, symbol, plan, result, notes, evaluation, entry_date) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (session["user_id"], symbol, plan, result, notes, eval_text, date.today().isoformat())
        )
        db().commit()
        flash("Jurnal trading berhasil ditambahkan beserta evaluasi!")
        return redirect(url_for("journal_page"))

    selected_month = request.args.get("month", date.today().strftime("%Y-%m"))
    js = db().execute(
        "SELECT * FROM journal WHERE user_id=? AND entry_date LIKE ? ORDER BY id DESC",
        (session["user_id"], f"{selected_month}%")
    ).fetchall()

    rows = ""
    for j in js:
        notes_display = j['notes'] or "-"
        eval_display = j['evaluation']
        if not eval_display and " | " in notes_display:
            parts = notes_display.split(" | ", 1)
            notes_display, eval_display = parts[0], parts[1]
        elif not eval_display:
            eval_display = auto_evaluate_trading(j['plan'], j['result'], notes_display)

        rows += f"""<tr>
            <td style="white-space:nowrap;">{j['entry_date']}</td>
            <td style="font-weight:bold; color:var(--cyan); white-space:nowrap;">{j['symbol']}</td>
            <td style="min-width:140px;">{j['plan']}</td>
            <td style="white-space:nowrap;">{j['result']}</td>
            <td style="min-width:140px;">{notes_display}</td>
            <td class="eval-cell">{eval_display}</td>
        </tr>"""

    body = f"""<div class="panel"><h2>Jurnal Trading</h2>
    <div class="row" style="align-items: end;">
        <div>
            <label>Filter Rekap Bulan:</label>
            <input type="month" value="{selected_month}" onchange="window.location.href='?month=' + this.value">
        </div>
        <div>
            <a href="/export/journal?month={selected_month}" class="btn-excel">⬇️ Download Rekap Bulan Ini (Excel)</a>
        </div>
    </div>

    <hr style="border-color: var(--line); margin: 20px 0;">

    <h2>Tambah Jurnal Baru</h2>
    <form method="post" class="row">
        <input name="symbol" placeholder="Pair (cth: BTCUSD)" required>
        <input name="plan" placeholder="Rencana" required>
        <input name="result" placeholder="Hasil (Profit/Loss)">
        <input name="notes" placeholder="Catatan">
        <button>Simpan</button>
    </form>
    <div class="table-responsive" style="margin-top:20px;">
        <table>
            <tr>
                <th>Tanggal</th>
                <th>Pair</th>
                <th>Plan</th>
                <th>Hasil</th>
                <th>Catatan</th>
                <th>Evaluasi Otomatis & Motivasi</th>
            </tr>
            {rows or '<tr><td colspan="6" class="muted" style="text-align:center;">Belum ada jurnal trading di bulan ini.</td></tr>'}
        </table>
    </div>
    </div>"""
    return page("Trading", body)

# ================= HALAMAN EVALUASI TERPISAH =================
@app.route("/evaluation")
@login_required
def evaluation_page():
    user = current_user()
    txs = db().execute("SELECT * FROM transactions WHERE user_id=? ORDER BY id DESC", (user["id"],)).fetchall()
    js = db().execute("SELECT * FROM journal WHERE user_id=? ORDER BY id DESC", (user["id"],)).fetchall()

    total_income = sum(t["amount"] for t in txs if t["kind"] == "Pemasukan")
    total_expense = sum(t["amount"] for t in txs if t["kind"] == "Pengeluaran")
    saldo = total_income - total_expense

    if total_income == 0 and total_expense == 0:
        finance_summary = "Belum ada aktivitas keuangan tercatat. Mulai catat pemasukan dan pengeluaranmu agar sistem bisa menganalisis kesehatan finansialmu."
    elif saldo < 0:
        finance_summary = f"⚠️ Peringatan Defisit: Pengeluaranmu (Rp {total_expense:,.0f}) lebih besar dari pemasukan (Rp {total_income:,.0f}). Segera pangkas pengeluaran non-primer!"
    elif total_income > 0 and (saldo / total_income) >= 0.3:
        saving_rate = (saldo / total_income) * 100
        finance_summary = f"🌟 Kesehatan Finansial Sangat Baik: Kamu berhasil mempertahankan rasio tabungan sebesar {saving_rate:.1f}% dari total pemasukan."
    else:
        finance_summary = "⚖️ Keuangan Cukup Stabil: Pemasukan masih menutup pengeluaran, namun tingkatkan porsi tabungan minimal 20% setiap bulan."

    total_trades = len(js)
    wins = sum(1 for j in js if j["result"] and ("profit" in j["result"].lower() or "tp" in j["result"].lower()))
    win_rate = (wins / total_trades * 100) if total_trades > 0 else 0

    quote, author = random.choice(ECONOMIST_QUOTES)

    tx_eval_rows = ""
    for t in txs[:8]:
        eval_text = t["evaluation"] or auto_evaluate_finance(t["kind"], t["category"], t["amount"], t["description"])
        tx_eval_rows += f"""<tr>
            <td style="white-space:nowrap;">{t['entry_date']}</td>
            <td style="white-space:nowrap;">{t['kind']} ({t['category']})</td>
            <td style="white-space:nowrap;">Rp {t['amount']:,.0f}</td>
            <td class="eval-cell">{eval_text}</td>
        </tr>"""

    tr_eval_rows = ""
    for j in js[:8]:
        eval_text = j["evaluation"] or auto_evaluate_trading(j["plan"], j["result"], j["notes"])
        tr_eval_rows += f"""<tr>
            <td style="white-space:nowrap;">{j['entry_date']}</td>
            <td style="white-space:nowrap; color:var(--cyan); font-weight:bold;">{j['symbol']}</td>
            <td style="white-space:nowrap;">{j['result'] or '-'}</td>
            <td class="eval-cell">{eval_text}</td>
        </tr>"""

    body = f"""
    <h1>📊 Evaluasi Otomatis & Motivasi Ekonomi</h1>
    <p class="muted">Ringkasan evaluasi terpisah dari saldo agar kamu fokus menganalisis kebiasaan finansial & trading.</p>

    <div class="quote-box">
        <div style="font-size:15px; font-style:italic; color:#eaf3ff;">"{quote}"</div>
        <div style="font-size:13px; color:var(--cyan); margin-top:8px; font-weight:bold;">— {author}</div>
    </div>

    <div class="grid">
        <div class="panel">
            <h2>💰 Evaluasi Keuangan Pribadi</h2>
            <p style="line-height:1.6;">{finance_summary}</p>
        </div>
        <div class="panel">
            <h2>📈 Evaluasi Performa Trading</h2>
            <p style="line-height:1.6;">Total Trade: <strong>{total_trades}</strong> • Win Rate: <strong style="color:#00ff88;">{win_rate:.1f}%</strong><br>
            {"Pertahankan konsistensi rencana trading dan manajemen risiko." if win_rate >= 50 else "Fokus perketat aturan Stop Loss dan hindari entry impulsif."}</p>
        </div>
    </div>

    <div class="panel">
        <h2>🧾 Riwayat Evaluasi Transaksi Terbaru</h2>
        <div class="table-responsive">
            <table>
                <tr><th>Tanggal</th><th>Transaksi</th><th>Nominal</th><th>Evaluasi & Kutipan Tokoh Ekonomi</th></tr>
                {tx_eval_rows or '<tr><td colspan="4" class="muted" style="text-align:center;">Belum ada data transaksi.</td></tr>'}
            </table>
        </div>
    </div>

    <div class="panel">
        <h2>🎯 Riwayat Evaluasi Jurnal Trading Terbaru</h2>
        <div class="table-responsive">
            <table>
                <tr><th>Tanggal</th><th>Pair</th><th>Hasil</th><th>Evaluasi & Kutipan Tokoh Ekonomi</th></tr>
                {tr_eval_rows or '<tr><td colspan="4" class="muted" style="text-align:center;">Belum ada data jurnal trading.</td></tr>'}
            </table>
        </div>
    </div>
    """
    return page("Evaluasi", body)

# ================= ROUTES EXPORT EXCEL (CSV) =================
@app.route('/export/transactions')
@login_required
def export_transactions():
    selected_month = request.args.get("month", date.today().strftime("%Y-%m"))
    si = io.StringIO()
    cw = csv.writer(si)
    cw.writerow(['Tanggal', 'Jenis', 'Kategori', 'Jumlah', 'Keterangan', 'Evaluasi Otomatis'])
    txs = db().execute("SELECT * FROM transactions WHERE user_id=? AND entry_date LIKE ? ORDER BY entry_date ASC", (session["user_id"], f"{selected_month}%")).fetchall()
    for t in txs:
        cw.writerow([t['entry_date'], t['kind'], t['category'], t['amount'], t['description'], t['evaluation'] or ''])

    filename = f"Laporan_Keuangan_{selected_month}.csv"
    return Response(si.getvalue(), mimetype="text/csv", headers={"Content-Disposition": f"attachment;filename={filename}"})

@app.route('/export/journal')
@login_required
def export_journal():
    selected_month = request.args.get("month", date.today().strftime("%Y-%m"))
    si = io.StringIO()
    cw = csv.writer(si)
    cw.writerow(['Tanggal', 'Pair', 'Rencana', 'Hasil', 'Catatan', 'Evaluasi Otomatis'])
    js = db().execute("SELECT * FROM journal WHERE user_id=? AND entry_date LIKE ? ORDER BY entry_date ASC", (session["user_id"], f"{selected_month}%")).fetchall()
    for j in js:
        cw.writerow([j['entry_date'], j['symbol'], j['plan'], j['result'], j['notes'], j['evaluation'] or ''])

    filename = f"Jurnal_Trading_{selected_month}.csv"
    return Response(si.getvalue(), mimetype="text/csv", headers={"Content-Disposition": f"attachment;filename={filename}"})

@app.route('/export/bisnis')
@login_required
def export_bisnis():
    user = current_user()
    profile_biz = db().execute("SELECT * FROM business_profiles WHERE user_id=?", (user["id"],)).fetchone()
    biz_name = profile_biz["business_name"] if profile_biz else "Usaha_Saya"
    safe_biz = secure_filename(biz_name) or "Usaha"

    si = io.StringIO()
    cw = csv.writer(si)
    cw.writerow(['Tanggal', 'Jenis Transaksi', 'Nominal', 'Nama Karyawan (Opsional)', 'Keterangan'])
    rows = db().execute("SELECT * FROM business_transactions WHERE user_id=? ORDER BY id ASC", (user["id"],)).fetchall()
    for r in rows:
        cw.writerow([r['entry_date'], r['kind'], r['amount'], r['employee_name'] or '-', r['description'] or '-'])

    return Response(si.getvalue(), mimetype="text/csv", headers={"Content-Disposition": f"attachment;filename=Laporan_Bisnis_{safe_biz}.csv"})

# ================= FITUR BISNIS (UNTUK SEMUA MEMBER) =================
@app.route("/bisnis", methods=["GET", "POST"])
@login_required
def bisnis_dashboard():
    user = current_user()

    # Pastikan profil bisnis user ada
    biz = db().execute("SELECT * FROM business_profiles WHERE user_id=?", (user["id"],)).fetchone()
    if not biz:
        db().execute("INSERT INTO business_profiles (user_id, business_name, initial_capital) VALUES (?, ?, ?)",
                     (user["id"], "Usaha Saya", 0))
        db().commit()
        biz = db().execute("SELECT * FROM business_profiles WHERE user_id=?", (user["id"],)).fetchone()

    if request.method == "POST":
        action = request.form.get("action")

        # Update Nama Usaha & Modal Awal
        if action == "update_profil_bisnis":
            business_name = request.form.get("business_name", "").strip() or "Usaha Saya"
            initial_capital = float(request.form.get("initial_capital") or 0)
            db().execute("UPDATE business_profiles SET business_name=?, initial_capital=? WHERE user_id=?",
                         (business_name, initial_capital, user["id"]))
            db().commit()
            flash("Profil & Modal Usaha berhasil disimpan!")

        # Tambah Transaksi Bisnis (Pemasukan / Pengeluaran / Gaji Karyawan Opsional)
        elif action == "tambah_transaksi_bisnis":
            kind = request.form.get("kind")
            amount = float(request.form.get("amount") or 0)
            employee_name = request.form.get("employee_name", "").strip()
            description = request.form.get("description", "").strip()

            if kind != "Gaji Karyawan":
                employee_name = ""

            db().execute(
                "INSERT INTO business_transactions (user_id, kind, amount, employee_name, description, entry_date) VALUES (?, ?, ?, ?, ?, ?)",
                (user["id"], kind, amount, employee_name, description, date.today().isoformat())
            )
            db().commit()
            flash(f"Transaksi bisnis ({kind}) berhasil dicatat!")

        # Reset Kas & Riwayat Bisnis
        elif action == "reset_bisnis":
            db().execute("DELETE FROM business_transactions WHERE user_id=?", (user["id"],))
            db().execute("UPDATE business_profiles SET initial_capital=0 WHERE user_id=?", (user["id"],))
            db().commit()
            flash("✅ Kas dan riwayat transaksi bisnis berhasil di-reset ke Rp 0!")

        return redirect(url_for("bisnis_dashboard"))

    # Hitung Keuangan Bisnis
    modal_usaha = float(biz["initial_capital"] or 0)
    total_pemasukan = db().execute(
        "SELECT COALESCE(SUM(amount), 0) FROM business_transactions WHERE user_id=? AND kind='Pemasukan'",
        (user["id"],)
    ).fetchone()[0]
    total_pengeluaran_umum = db().execute(
        "SELECT COALESCE(SUM(amount), 0) FROM business_transactions WHERE user_id=? AND kind='Pengeluaran'",
        (user["id"],)
    ).fetchone()[0]
    total_gaji_karyawan = db().execute(
        "SELECT COALESCE(SUM(amount), 0) FROM business_transactions WHERE user_id=? AND kind='Gaji Karyawan'",
        (user["id"],)
    ).fetchone()[0]

    total_seluruh_pengeluaran = total_pengeluaran_umum + total_gaji_karyawan
    sisa_uang = modal_usaha + total_pemasukan - total_seluruh_pengeluaran

    tx_bisnis = db().execute(
        "SELECT * FROM business_transactions WHERE user_id=? ORDER BY id DESC",
        (user["id"],)
    ).fetchall()

    rows_bisnis = ""
    for b in tx_bisnis:
        if b["kind"] == "Pemasukan":
            badge_color = "#00ff88"
        elif b["kind"] == "Gaji Karyawan":
            badge_color = "#ffeb3b"
        else:
            badge_color = "#ff4f4f"

        karyawan_txt = b["employee_name"] if b["employee_name"] else "-"
        rows_bisnis += f"""<tr>
            <td style="white-space:nowrap;">{b['entry_date']}</td>
            <td style="color:{badge_color}; font-weight:bold; white-space:nowrap;">{b['kind']}</td>
            <td style="white-space:nowrap;">Rp {b['amount']:,.0f}</td>
            <td style="white-space:nowrap;">{karyawan_txt}</td>
            <td>{b['description'] or '-'}</td>
        </tr>"""

    body = f"""
    <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:10px; margin-bottom:10px;">
        <div>
            <h1 style="margin-bottom:4px;">💼 Manajemen Bisnis: <span style="color:#00ff88;">{biz['business_name']}</span></h1>
            <p class="muted" style="margin:0;">Kelola modal, pemasukan, pengeluaran, gaji karyawan (opsional), dan sisa uang usaha.</p>
        </div>
        <form method="post" style="width:auto; margin:0;" onsubmit="return confirm('Reset modal dan seluruh riwayat transaksi bisnis menjadi Rp 0?')">
            <input type="hidden" name="action" value="reset_bisnis">
            <button type="submit" class="btn-reset">🔄 Reset Kas Bisnis</button>
        </form>
    </div>

    <!-- RINGKASAN KEUANGAN BISNIS -->
    <div class="grid">
        <div class="stat">
            <small>Sisa Uang (Kas Usaha)</small>
            <strong style="color: var(--cyan); font-size: 25px;">Rp {sisa_uang:,.0f}</strong>
        </div>
        <div class="stat">
            <small>Modal Usaha</small>
            <strong style="color: #ffeb3b;">Rp {modal_usaha:,.0f}</strong>
        </div>
        <div class="stat">
            <small>Total Pemasukan</small>
            <strong style="color: #00ff88;">Rp {total_pemasukan:,.0f}</strong>
        </div>
        <div class="stat">
            <small>Total Pengeluaran{f' (Termasuk Gaji Rp {total_gaji_karyawan:,.0f})' if total_gaji_karyawan > 0 else ''}</small>
            <strong style="color: #ff4f4f;">Rp {total_seluruh_pengeluaran:,.0f}</strong>
        </div>
    </div>

    <!-- FORM PENGATURAN USAHA & INPUT TRANSAKSI -->
    <div class="row" style="align-items: start; margin-top: 20px;">
        <div class="panel">
            <h2>🏪 Pengaturan Nama Usaha & Modal</h2>
            <form method="post">
                <input type="hidden" name="action" value="update_profil_bisnis">
                <label>Nama Usaha</label>
                <input name="business_name" value="{biz['business_name']}" placeholder="Contoh: Kopi Kenangan Senja" required>
                <label>Modal Usaha (Rp)</label>
                <input type="number" name="initial_capital" value="{int(modal_usaha)}" placeholder="Contoh: 5000000" required>
                <button>Simpan Nama Usaha & Modal</button>
            </form>
        </div>

        <div class="panel">
            <h2>➕ Catat Transaksi Bisnis</h2>
            <form method="post">
                <input type="hidden" name="action" value="tambah_transaksi_bisnis">
                <label>Jenis Transaksi</label>
                <select name="kind" id="bizKind" onchange="toggleKaryawanField()" required>
                    <option value="Pemasukan">Pemasukan Usaha</option>
                    <option value="Pengeluaran">Pengeluaran Usaha</option>
                    <option value="Gaji Karyawan">Gaji Karyawan (Opsional)</option>
                </select>

                <div id="karyawanBox" style="display:none;">
                    <label>Nama Karyawan (Opsional)</label>
                    <input name="employee_name" placeholder="Kosongkan jika tidak perlu / nama karyawan">
                </div>

                <label>Nominal (Rp)</label>
                <input type="number" name="amount" placeholder="Jumlah Uang" required>

                <label>Keterangan</label>
                <input name="description" placeholder="Contoh: Penjualan harian / Beli bahan baku">

                <button>Simpan Transaksi Bisnis</button>
            </form>
        </div>
    </div>

    <!-- TABEL RIWAYAT BISNIS -->
    <div class="panel" style="margin-top: 10px;">
        <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom: 15px; flex-wrap: wrap; gap: 10px;">
            <h2 style="margin:0;">📋 Riwayat Keuangan {biz['business_name']}</h2>
            <a href="/export/bisnis" class="btn-excel" style="margin:0;">⬇️ Download Laporan Bisnis (Excel)</a>
        </div>
        <div class="table-responsive">
            <table>
                <tr>
                    <th>Tanggal</th>
                    <th>Jenis</th>
                    <th>Nominal</th>
                    <th>Karyawan (Opsional)</th>
                    <th>Keterangan</th>
                </tr>
                {rows_bisnis or '<tr><td colspan="5" class="muted" style="text-align:center;">Belum ada transaksi bisnis tercatat.</td></tr>'}
            </table>
        </div>
    </div>

    <script>
        function toggleKaryawanField() {{
            var kind = document.getElementById('bizKind').value;
            var box = document.getElementById('karyawanBox');
            box.style.display = (kind === 'Gaji Karyawan') ? 'block' : 'none';
        }}
    </script>
    """
    return page("Bisnis", body)

@app.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    user = current_user()
    if request.method == "POST":
        display = request.form.get("display_name")
        bio = request.form.get("bio")
        photo = user["photo"]

        file = request.files.get("photo")
        if file and file.filename:
            filename = secure_filename(file.filename)
            filename = f"user_{user['id']}_{int(datetime.now().timestamp())}_{filename}"
            filepath = os.path.join(UPLOAD_DIR, filename)
            file.save(filepath)
            photo = filename

        db().execute("UPDATE users SET display_name=?, bio=?, photo=? WHERE id=?", (display, bio, photo, user["id"]))
        db().commit()
        flash("Profil berhasil diperbarui!")
        return redirect(url_for("profile"))

    photo_url = url_for('uploaded_file', filename=user['photo']) if user['photo'] else 'https://ui-avatars.com/api/?name=' + user['display_name'] + '&background=42e8ff&color=000'

    body = f"""<div class="panel" style="max-width:400px; margin: 0 auto;">
    <h2>Profil Pengguna</h2>
    <form method="post" enctype="multipart/form-data">
        <div style="text-align:center; margin-bottom: 15px;">
            <img src="{photo_url}" class="avatar" style="width: 100px; height: 100px;">
        </div>
        <label>Ganti Foto Profil (Opsional)</label>
        <input type="file" name="photo" accept="image/png, image/jpeg, image/webp">
        <label>Nama Tampilan</label><input name="display_name" value="{user['display_name']}">
        <label>Bio</label><textarea name="bio">{user['bio'] or ''}</textarea>
        <button>Simpan Perubahan</button>
    </form></div>"""
    return page("Profil", body)

@app.route("/admin")
@admin_required
def admin_page():
    users = db().execute("""
        SELECT u.*,
               (SELECT COALESCE(SUM(amount), 0) FROM transactions WHERE user_id = u.id AND kind = 'Pemasukan') as total_income,
               (SELECT COALESCE(SUM(amount), 0) FROM transactions WHERE user_id = u.id AND kind = 'Pengeluaran') as total_expense
        FROM users u ORDER BY u.id ASC
    """).fetchall()

    rows = ""
    for u in users:
        income_fmt = f"Rp {u['total_income']:,.0f}"
        expense_fmt = f"Rp {u['total_expense']:,.0f}"

        actions = f"""<a href="{url_for('admin_edit', user_id=u['id'])}" class="btn-edit">Edit</a>"""
        if u['id'] != current_user()['id']:
            actions += f"""<a href="{url_for('admin_delete', user_id=u['id'])}" class="btn-delete" onclick="return confirm('Yakin ingin menghapus member ini?')">Hapus</a>"""

        rows += f"""
        <tr>
            <td>{u['id']}</td>
            <td>{u['username']}</td>
            <td>{u['display_name']}</td>
            <td><strong style="color:var(--cyan);">{u['role'].upper()}</strong></td>
            <td style="color:#00ff88;">{income_fmt}</td>
            <td style="color:#ff4f4f;">{expense_fmt}</td>
            <td>{actions}</td>
        </tr>
        """

    body = f"""<div class="panel">
    <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom: 20px;">
        <h2 style="margin:0;">Admin Panel</h2>
        <a href="{url_for('admin_add')}" class="btn-add">+ Tambah Member</a>
    </div>
    <div class="table-responsive">
        <table>
            <tr><th>ID</th><th>Username</th><th>Nama</th><th>Role</th><th>Pemasukan</th><th>Pengeluaran</th><th>Aksi</th></tr>
            {rows}
        </table>
    </div>
    </div>"""
    return page("Admin Panel", body)

@app.route("/admin/add", methods=["GET", "POST"])
@admin_required
def admin_add():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        display = request.form.get("display_name", "").strip() or username
        password = request.form.get("password", "")
        role = request.form.get("role", "member")

        if len(username) < 3 or len(password) < 12:
            flash("Username min 3 karakter, password min 12 karakter.")
        else:
            try:
                db().execute("INSERT INTO users(username,password_hash,role,display_name) VALUES(?,?,?,?)",
                             (username, generate_password_hash(password), role, display))
                db().commit()
                flash("Member berhasil ditambahkan!")
                return redirect(url_for("admin_page"))
            except sqlite3.IntegrityError:
                flash("Username sudah digunakan.")

    body = """<div class="panel" style="max-width:400px; margin: 0 auto;">
    <h2>Tambah Member Baru</h2>
    <form method="post">
        <label>Username</label><input name="username" required minlength="3">
        <label>Nama Tampilan</label><input name="display_name">
        <label>Kata Sandi (min 12 karakter)</label><input type="password" name="password" required minlength="12">
        <label>Role / Jabatan Sistem</label>
        <select name="role">
            <option value="member">Member (Biasa)</option>
            <option value="admin">Admin (Full Akses)</option>
        </select>
        <button style="margin-top:20px;">Simpan Member</button>
        <a href="{0}" style="display:block; text-align:center; margin-top:15px; color:var(--muted); text-decoration:none;">Batal</a>
    </form></div>""".format(url_for('admin_page'))
    return page("Tambah Member", body)

@app.route("/admin/edit/<int:user_id>", methods=["GET", "POST"])
@admin_required
def admin_edit(user_id):
    user = db().execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
    if not user:
        flash("User tidak ditemukan.")
        return redirect(url_for("admin_page"))

    if request.method == "POST":
        display = request.form.get("display_name")
        role = request.form.get("role")
        bio = request.form.get("bio", "")

        db().execute("UPDATE users SET display_name=?, role=?, bio=? WHERE id=?", (display, role, bio, user_id))
        db().commit()
        flash("Data member berhasil diperbarui!")
        return redirect(url_for("admin_page"))

    body = f"""<div class="panel" style="max-width:400px; margin: 0 auto;">
    <h2>Edit Member: {user['username']}</h2>
    <form method="post">
        <label>Nama Tampilan</label><input name="display_name" value="{user['display_name']}">
        <label>Role / Jabatan Sistem</label>
        <select name="role">
            <option value="member" {'selected' if user['role']=='member' else ''}>Member (Biasa)</option>
            <option value="admin" {'selected' if user['role']=='admin' else ''}>Admin (Full Akses)</option>
        </select>
        <label>Bio</label><textarea name="bio">{user['bio'] or ''}</textarea>
        <button style="margin-top:20px;">Simpan Perubahan</button>
        <a href="{url_for('admin_page')}" style="display:block; text-align:center; margin-top:15px; color:var(--muted); text-decoration:none;">Batal</a>
    </form></div>"""
    return page("Edit Member", body)

@app.route("/admin/delete/<int:user_id>")
@admin_required
def admin_delete(user_id):
    if user_id == current_user()['id']:
        flash("Anda tidak bisa menghapus akun Anda sendiri!")
        return redirect(url_for("admin_page"))

    db().execute("DELETE FROM transactions WHERE user_id=?", (user_id,))
    db().execute("DELETE FROM journal WHERE user_id=?", (user_id,))
    db().execute("DELETE FROM business_transactions WHERE user_id=?", (user_id,))
    db().execute("DELETE FROM business_profiles WHERE user_id=?", (user_id,))
    db().execute("DELETE FROM users WHERE id=?", (user_id,))
    db().commit()
    flash("Member berhasil dihapus.")
    return redirect(url_for("admin_page"))

@app.route('/uploads/<filename>')
def uploaded_file(filename):
    return send_from_directory(UPLOAD_DIR, filename)

@app.errorhandler(413)
def too_large(e):
    flash("File terlalu besar! Maksimal 2MB.")
    return redirect(url_for("profile"))

if __name__ == "__main__":
    app.run(debug=True)
