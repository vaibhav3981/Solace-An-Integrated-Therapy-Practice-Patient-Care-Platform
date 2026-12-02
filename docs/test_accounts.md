# MindPath development test accounts

These credentials are for local development and automated testing only. Never reuse this password in production.

Shared password: `MindPath123!`

| Role | Name | Email | Linked profile | Expected visible data |
|---|---|---|---|---|
| Admin | Ava Admin | `admin1@mindpath.test` | None | Full practice data and all administrative workflows |
| Admin | Noah Admin | `admin2@mindpath.test` | None | Full practice data and all administrative workflows |
| Admin | Mia Admin | `admin3@mindpath.test` | None | Full practice data and all administrative workflows |
| Therapist | Dr. Elena Rossi | `therapist1@mindpath.test` | Therapist profile, CBT/Humanistic | Luca Ferri, Elena's appointments, notes, and group |
| Therapist | Dr. Marco Bianchi | `therapist2@mindpath.test` | Therapist profile, DBT/Psychodynamic | Giulia Romano, Marco's appointments, notes, and group |
| Therapist | Dr. Sofia Conti | `therapist3@mindpath.test` | Therapist profile, ACT/CBT | Matteo Esposito, Sofia's appointments, notes, and group |
| Patient | Luca Ferri | `patient1@mindpath.test` | Patient profile assigned to Elena | Luca's appointments, mood history, and exercises |
| Patient | Giulia Romano | `patient2@mindpath.test` | Patient profile assigned to Marco | Giulia's appointments, mood history, and exercises |
| Patient | Matteo Esposito | `patient3@mindpath.test` | Patient profile assigned to Sofia | Matteo's appointments, mood history, and exercises |

Seed or refresh these accounts manually:

```bash
cd backend
source venv/bin/activate
python -m app.seed_test_data
```

The command is idempotent and is never run automatically during application startup.
