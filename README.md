# 🫀 Pulse & Plate

**Know your blood pressure risk, see why, and get a meal and exercise plan that has been safety-checked by code.**

### [▶ Try it live](https://frontend-production-67a6.up.railway.app)

![Python](https://img.shields.io/badge/Python-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![XGBoost](https://img.shields.io/badge/XGBoost-EC6B23)
![SHAP](https://img.shields.io/badge/SHAP-7A3E9D)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-4169E1?logo=postgresql&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-2496ED?logo=docker&logoColor=white)

> **The AI proposes, code decides.** The language model drafts each plan, but nothing reaches the user until code has checked it against USDA food data and safety rules.

## Architecture

```mermaid
flowchart TD
    U["👤 Patient<br/>18 health and lifestyle answers"] --> API["FastAPI back end"]
    API --> ML["XGBoost risk model<br/>+ SHAP explanations"]
    ML --> R["Risk score and top reasons"]
    R --> LLM["AI drafts a meal<br/>and exercise plan"]
    KB[("Health guidelines<br/>and vetted menu")] --> LLM
    LLM --> CHK{"Code checks<br/>nutrition and safety"}
    USDA[("USDA food data")] --> CHK
    CHK -->|"Fails: fix and retry"| LLM
    CHK -->|"Passes"| P["✅ Personalized plan"]
    CHK -->|"Still fails"| RB["Rule-based plan builder"]
    RB -->|"Same checks"| P

    classDef user fill:#dbeafe,stroke:#2563eb,color:#1e3a8a
    classDef ai fill:#ede9fe,stroke:#7c3aed,color:#4c1d95
    classDef data fill:#fef3c7,stroke:#d97706,color:#78350f
    classDef safe fill:#dcfce7,stroke:#16a34a,color:#14532d
    class U,API,R user
    class ML,LLM ai
    class KB,USDA data
    class CHK,RB,P safe
```

## What it does

- **Predicts risk** with a model trained on 5,250 adults from the CDC's NHANES 2017–2018 survey
- **Explains the result** by showing which factors raised or lowered the score
- **Builds a plan** around the person's cuisine, diet, dislikes and fitness level
- **Reads meals in plain English**, such as "a burger and a cup of strawberries", and looks up the nutrients
- **Connects patients and clinicians** through check-ins, questions and plan review

## Results

| Measure | Result |
|---|---|
| Held-out AUC | **0.802** (95% interval 0.775–0.828) |
| Test set | 1,050 people the model had not seen |

## Safety by design

- Never gives medication advice
- Refers people with kidney disease, or who are pregnant or breastfeeding, to a clinician instead of generating a plan
- Falls back to a rule-based plan when the AI draft fails its checks

📄 **[Setup, data and known limits](docs/DETAILS.md)**

<sub>Team project (Group 3, TECH646), Purdue University Northwest. Educational prototype: not a medical device and not medical advice.</sub>
