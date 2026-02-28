---

# ShrinkIt

This is a url shortener. It uses Flask for the back and just plain javascript for the front. It has a chart so you can see if people are actually clicking your links or if you are just talking to yourself.

### how to run this thing

**if you have docker:**
just run `docker compose up --build`.
frontend is at port 8080. backend is at port 5000.

**if you dont have docker:**
go into the backend folder.
`pip install -r requirements.txt`
`python -c "from app import init_db; init_db()"`
`python app.py`

then for the frontend, just open index.html in a browser. or run `npx serve .` if you want to be fancy.

---

### the rate limiter

i wrote a basic rate limiter in python so people dont spam the database. it tracks your ip address.

it works like this:
you get 5 tries every 60 seconds. if you go over that, the server sends a 429 error. the frontend catches this, looks at the "retry_after" number the server sent, and makes you wait with a countdown timer.

its all in-memory, so if the server restarts, the limits reset. i didnt want to setup redis for a tiny project.

---

### the api

**POST /api/shorten**
send it a url like `{ "url": "https://google.com" }`.
it gives you back a short link.

**GET /{alias}**
this is what you actually click. it redirects you to the long url and adds +1 to the click count in the database.

**GET /api/urls**
just lists everything you've shortened so far.

**GET /api/analytics/{alias}**
gives you a list of clicks for the last 7 days. the frontend uses this to draw the bar chart.

---

### stuff i used

- flask (python)
- sqlite (database)
- chart.js (for the graph)
- vanilla js (no frameworks)

license: do whatever you want with it.

---
