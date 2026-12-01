# DataLens 📊
### AI-Powered Data Quality & Analytics Copilot 

DataLens is a web-based platform that helps users upload, explore, clean, analyze, and understand CSV datasets. It combines automated data profiling, interactive data cleaning, visual analytics, and AI-powered insights in one application, with user authentication and persistent dataset storage.

## Features

- **CSV Upload & Profiling:** Analyze dataset structure, data types, missing values, duplicates, and statistics.
- **Data Quality Assessment:** Identify missing values, duplicates, outliers, and inconsistencies.
- **Interactive Data Cleaning:** Rename, remove, replace, standardize, convert, and filter data.
- **Cleaning Preview & Undo:** Preview changes and undo individual operations.
- **Reusable Cleaning Recipes:** Save and reuse cleaning workflows.
- **Python Code Generation:** Generate and download Python code for cleaning operations.
- **Data Export:** Download cleaned datasets in CSV and Excel formats.
- **PDF Analytics Reports:** Generate reports with quality metrics, insights, and visualizations.
- **Interactive Dashboards:** Explore datasets through charts, KPIs, and analytical insights.
- **AI-Powered Q&A:** Ask natural language questions about datasets using Groq API.
- **User Authentication:** Sign up, log in, and manage user sessions.
- **Dataset Persistence:** Store and access personal datasets across sessions.
- **Saved Charts:** Save charts and column preferences to your account.

## Tech Stack

| Category | Technologies |
|---|---|
| Backend | Python, FastAPI, Pandas, NumPy |
| Frontend | React, JavaScript, Vite, CSS |
| Database | PostgreSQL, SQLAlchemy, Alembic |
| Authentication | Argon2, Session-based Authentication |
| AI Integration | Groq API |
| Visualization | Recharts, Matplotlib |
| Data Export | ReportLab, OpenPyXL |
| Tools | Docker, Git, GitHub, Swagger UI |

## Project Structure

```text
DataLens/
├── backend/
│   ├── app/
│   ├── alembic/
│   ├── docker/
│   ├── tests/
│   ├── requirements.txt
│   └── .env.example
├── frontend/
│   ├── src/
│   │   ├── auth/
│   │   ├── components/
│   │   └── pages/
│   └── package.json
└── README.md
```

## Getting Started

### Prerequisites
- Python 3.10+
- Node.js and npm
- Docker Desktop
- Groq API key

### 1. Clone the Repository

```bash
git clone https://github.com/preeyankaa/DataLens.git
cd DataLens
```

### 2. Backend Setup

```bash
cd backend
python -m venv .venv
```

Activate the environment and install dependencies:

```bash
pip install -r requirements.txt
```

Create `.env` using `.env.example` and configure your Groq API key and database settings.

### 3. Start PostgreSQL

From the `backend` directory:

```bash
docker compose up -d db
```

Run database migrations:

```bash
alembic upgrade head
```

### 4. Start Backend

```bash
uvicorn app.main:app --reload
```

Backend: `http://127.0.0.1:8000`

API Documentation: `http://127.0.0.1:8000/docs`

### 5. Start Frontend

Open another terminal:

```bash
cd frontend
npm install
npm run dev
```

Open the local URL displayed in the terminal.

## Application Workflow

1. Create an account or log in.
2. Upload a CSV dataset.
3. Explore data profiles and quality metrics.
4. Preview and apply cleaning operations.
5. Save and reuse cleaning recipes.
6. Explore interactive dashboards and AI-generated insights.
7. Ask questions about your dataset.
8. Export cleaned data and analytics reports.
9. Access saved datasets and charts across sessions.

---

**Developed by Priyanka Bhandari**

[GitHub](https://github.com/preeyankaa) · [Portfolio](https://priyankaB-portfolio.vercel.app)
