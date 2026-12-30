import io, os, json, sqlite3, secrets, hashlib, urllib.request
from pathlib import Path
import time
import numpy as np, pandas as pd
import report
from fastapi import FastAPI, UploadFile, HTTPException, Header, Depends
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel

ROOT = Path(__file__).parent; DATA = ROOT/"data"; DATA.mkdir(exist_ok=True)
def q(sql, *a):
    c = sqlite3.connect(DATA/"app.db")
    with c: rows = c.execute(sql, a).fetchall()
    c.close(); return rows
for s in ("users(email TEXT PRIMARY KEY,salt BLOB,hash BLOB)","tokens(token TEXT PRIMARY KEY,email TEXT)",
          "sets(id TEXT PRIMARY KEY,email TEXT,name TEXT)"): q("CREATE TABLE IF NOT EXISTS "+s)
q("CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY,email TEXT,expires REAL)")
q("DROP TABLE IF EXISTS tokens")
FAILS = {}
app = FastAPI(title="SmartData AI")

class Cred(BaseModel): email: str; password: str
def pw(p, salt): return hashlib.pbkdf2_hmac("sha256", p.encode(), salt, 200000)
def issue(email):
    t = secrets.token_urlsafe(32); q("INSERT INTO sessions VALUES(?,?,?)", t, email, time.time()+86400); return {"token": t}
@app.post("/api/register")
def register(c: Cred):
    if "@" not in c.email or len(c.password) < 8: raise HTTPException(400, "Enter a valid email and 8+ character password")
    salt = os.urandom(16)
    try: q("INSERT INTO users VALUES(?,?,?)", c.email.lower(), salt, pw(c.password, salt))
    except sqlite3.IntegrityError: raise HTTPException(400, "Account already exists")
    return issue(c.email.lower())
@app.post("/api/login")
def login(c: Cred):
    key = c.email.lower()
    recent = [t for t in FAILS.get(key, []) if t > time.time()-900]
    if len(recent) >= 5: raise HTTPException(429, "Too many attempts. Try again in 15 minutes")
    r = q("SELECT salt,hash FROM users WHERE email=?", c.email.lower())
    if not r or not secrets.compare_digest(pw(c.password, r[0][0]), r[0][1]):
        FAILS[key] = recent+[time.time()]
        raise HTTPException(401, "Wrong email or password")
    FAILS.pop(key, None)
    return issue(c.email.lower())
def user(authorization: str = Header("")):
    r = q("SELECT email FROM sessions WHERE token=? AND expires>?", authorization.removeprefix("Bearer "), time.time())
    if not r: raise HTTPException(401, "Please log in")
    return r[0][0]

def save(df, email, name):
    i = secrets.token_hex(8); df.to_csv(DATA/f"{i}.csv", index=False)
    q("INSERT INTO sets VALUES(?,?,?)", i, email, name); return {"id": i, "name": name}
def load(i, email):
    r = q("SELECT name FROM sets WHERE id=? AND email=?", i, email)
    if not r: raise HTTPException(404, "Dataset not found")
    return pd.read_csv(DATA/f"{i}.csv"), r[0][0]

@app.post("/api/datasets")
async def upload(file: UploadFile, email=Depends(user)):
    raw = await file.read(10_000_001); ext = Path(file.filename).suffix.lower()
    if len(raw) > 10_000_000 or ext not in (".csv", ".xlsx", ".xls"): raise HTTPException(400, "Use a CSV or Excel file under 10 MB")
    try: df = pd.read_csv(io.BytesIO(raw)) if ext == ".csv" else pd.read_excel(io.BytesIO(raw))
    except Exception: raise HTTPException(400, "Could not read this file")
    if df.empty: raise HTTPException(400, "The file has no rows")
    df.columns = df.columns.astype(str)
    return save(df, email, Path(file.filename).stem)
@app.get("/api/datasets")
def datasets(email=Depends(user)):
    return [{"id": i, "name": n} for i, n in q("SELECT id,name FROM sets WHERE email=?", email)]

def summarize(df):
    num = df.select_dtypes("number"); anomalies = {}
    for c in num:
        a, b = num[c].quantile([.25, .75]); k = 1.5*(b-a)
        anomalies[c] = int(((num[c] < a-k) | (num[c] > b+k)).sum())
    missing = int(df.isna().sum().sum()); dup = int(df.duplicated().sum())
    return {"rows": len(df), "cols": df.shape[1], "missing": missing, "missing_by_column": {c: int(n) for c, n in df.isna().sum().items()}, "duplicates": dup,
      "quality": round(max(0, 100*(1-missing/df.size-dup/len(df))), 1),
      "numeric": list(num.columns), "columns": list(df.columns), "anomalies": anomalies,
      "stats": json.loads(num.describe().to_json()) if len(num.columns) else {},
      "correlation": json.loads(num.corr().round(2).to_json()),
      "preview": json.loads(df.head(10).to_json(orient="records"))}
@app.get("/api/datasets/{i}")
def detail(i: str, email=Depends(user)): return summarize(load(i, email)[0])

@app.post("/api/datasets/{i}/clean")
def clean(i: str, email=Depends(user)):
    df, name = load(i, email); df = df.drop_duplicates().copy()
    for c in df:
        if df[c].isna().any() and df[c].notna().any():
            df[c] = df[c].fillna(df[c].median() if pd.api.types.is_numeric_dtype(df[c]) else df[c].mode()[0])
    return save(df, email, name+"_cleaned")
@app.get("/api/datasets/{i}/download")
def download(i: str, email=Depends(user)): return Response(load(i, email)[0].to_csv(index=False), media_type="text/csv")

def col(df, c):
    if c not in df: raise HTTPException(400, "Unknown column")
    return df[c]
@app.get("/api/datasets/{i}/chart")
def chart(i: str, x: str, y: str, email=Depends(user)):
    df = load(i, email)[0]
    g = pd.to_numeric(col(df, y), errors="coerce").groupby(col(df, x).astype(str)).sum().head(50)
    return {"labels": list(g.index), "values": g.tolist()}
@app.get("/api/datasets/{i}/forecast")
def forecast(i: str, date: str, target: str, email=Depends(user)):
    df = load(i, email)[0]
    s = pd.Series(pd.to_numeric(col(df, target), errors="coerce").values,
                  index=pd.to_datetime(col(df, date), errors="coerce", format="mixed"))
    s = s[s.index.notna()].dropna().sort_index()
    m = s.resample("MS").sum(min_count=1).dropna()
    if len(m) < 6: raise HTTPException(400, "Need at least 6 months of data to forecast")
    t = np.array([(d.year-m.index[0].year)*12+d.month-m.index[0].month for d in m.index])
    slope, base = np.polyfit(t, m.values, 1); err = 1.96*np.std(m.values-(slope*t+base), ddof=2)
    out = []
    for k in range(1, 7):
        v = slope*(t[-1]+k)+base
        out.append({"label": str((m.index[-1]+pd.DateOffset(months=k)).date())[:7], "value": round(v, 2),
                    "low": round(v-err, 2), "high": round(v+err, 2)})
    return {"history": {str(d.date())[:7]: v for d, v in m.items()}, "forecast": out}

class Ask(BaseModel): question: str
@app.post("/api/datasets/{i}/ask")
def ask(i: str, a: Ask, email=Depends(user)):
    key = os.getenv("GEMINI_API_KEY")
    if not key: raise HTTPException(503, "Add GEMINI_API_KEY to .env to use the AI Copilot")
    s = summarize(load(i, email)[0]); s.pop("preview")
    prompt = f"Answer only from these computed statistics. Say if they are insufficient.\n{json.dumps(s)}\nQuestion: {a.question[:500]}"
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{os.getenv('GEMINI_MODEL','gemini-flash-latest')}:generateContent"
    req = urllib.request.Request(url, json.dumps({"contents":[{"parts":[{"text":prompt}]}]}).encode(),
          {"Content-Type":"application/json","x-goog-api-key":key})
    try:
        r = json.load(urllib.request.urlopen(req, timeout=60))
        return {"answer": r["candidates"][0]["content"]["parts"][0]["text"]}
    except Exception: raise HTTPException(502, "Gemini request failed. Check your key and model name")

@app.post("/api/logout")
def logout(authorization: str = Header("")):
    q("DELETE FROM sessions WHERE token=?", authorization.removeprefix("Bearer ")); return {}
@app.delete("/api/datasets/{i}")
def remove(i: str, email=Depends(user)):
    load(i, email); q("DELETE FROM sets WHERE id=?", i); (DATA/f"{i}.csv").unlink(); return {}
@app.get("/api/datasets/{i}/report")
def pdf(i: str, email=Depends(user)):
    df, name = load(i, email)
    return Response(report.build(df, name, summarize(df)), media_type="application/pdf")

@app.get("/")
def home(): return FileResponse(ROOT/"static/index.html")
