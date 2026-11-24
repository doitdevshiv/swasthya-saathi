# Swasthya Saathi

A rural health-help website for India, inspired by the open-source Gramin AI project.
Patients can talk to an AI health assistant (by voice or text), learn the danger signs of conditions
that kill or disable people in villages, find nearby hospitals, and consult verified doctors.
Doctors and health workers register and are verified by an admin team. Everything is stored in one
database that the admin team can monitor and change.

SMS and IVR phone calls are not included yet (they need a registered number and DLT approval).

## What is inside

| Part | Where |
|---|---|
| Patient website in English, Hindi and Marathi | `static/` |
| AI assistant (voice in/out, text) with fixed emergency rules | `app/routers/chat.py`, `app/safety.py` |
| 11 danger-sign guides (pregnancy, newborn, child diarrhoea, pneumonia, fever, snakebite, heart/stroke, poisoning, animal bite, heatstroke, bleeding/burns/accidents) | `content/dangers.json` |
| Hospital locator (your own verified list plus OpenStreetMap) | `app/routers/hospitals.py` |
| Doctor and health-worker registration and verification | `app/routers/doctors.py` |
| Doctor consultation (chat, optional video link) | `app/routers/consult.py` |
| Admin console and database editor | `admin_ui/`, `app/routers/admin.py` |

## Run it

```bash
pip install -r requirements.txt
cp .env.example .env            # then edit it
export $(grep -v '^#' .env | xargs)
python manage.py create-admin --name "Your Name" --email you@example.org
python manage.py seed-demo      # optional: clearly labelled sample records
uvicorn app.main:app --port 8000
```

Open `http://localhost:8000`. The admin console is at `/admin`.
Voice input needs Chrome (or another browser with speech recognition) and works on `localhost` or HTTPS.
Run `pytest` to run the tests.

## AI assistant

Set `ANTHROPIC_API_KEY` in `.env` for the AI replies. Without it the site still works, the emergency
rules still run, and the chat shows a fixed message. Emergency words in English, Hindi and Marathi are
caught by fixed rules before any AI answer. Message text is not stored.

## Admin team and privacy

- Admin accounts can only be created with `manage.py`. There is no admin sign-up on the website.
- Admin sessions use a separate, shorter login. Patient and doctor accounts cannot reach any admin API.
- Set `ADMIN_IP_ALLOWLIST` to limit the admin console to your office or VPN addresses.
- Every admin change (verify doctor, edit user, edit hospital, import, delete) is written to the audit log.
- Doctor documents are stored outside the public folder and only an admin can open them.
- Patients can delete their own account from the account page.

## Verifying doctors

New registrations wait in Admin > Doctors. Check the name and registration number against the NMC
Indian Medical Register or the state council (nurses, pharmacists and others have their own councils),
compare with the uploaded proof, then approve or reject with a note. Only verified people can see or
answer consultation requests.

## Hospitals

OpenStreetMap results are not verified. They are shown with a warning to call first. Add and verify your
own facilities in Admin > Hospitals (one by one or by CSV import). Verified entries show their check date.

## Before real use

- Use HTTPS and set `COOKIE_SECURE=1`. Use PostgreSQL (`DATABASE_URL`) instead of SQLite.
- Have a lawyer and a medical adviser review it against India's telemedicine guidelines and data
  protection rules. The AI gives general information only and must not prescribe or diagnose.
- Have native speakers and clinicians review the Hindi and Marathi guides before launch.
- Add more languages by adding `static/i18n/<code>.json` and a section in `content/dangers.json`.
- Phone OTP login, SMS and IVR need your registered number and DLT approval first.
