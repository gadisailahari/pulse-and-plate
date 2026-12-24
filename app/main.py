import os
from fastapi import FastAPI, HTTPException, Query, Depends, Header
from fastapi.middleware.cors import CORSMiddleware
from pydantic import Field
from typing import List, Optional, Annotated
from app.ml.risk_model import run_risk_prediction, run_explainability
from app.ml.dietary_guidance import generate_core_guidance, personalize_presentation, format_report
from app import database
from app.security import Guard, SafeModel, limited, require_staff
try:
    from app.plan_routes import router as plan_router, init_plan_tables
    _PLAN_ERR = None
except Exception as _e:
    plan_router, init_plan_tables = (None, None)
    _PLAN_ERR = f'{type(_e).__name__}: {_e}'
try:
    from app.diet_text import router as diet_router
    _DIET_ERR = None
except Exception as _e:
    diet_router = None
    _DIET_ERR = f'{type(_e).__name__}: {_e}'
try:
    from app.care import router as care_router, init_care_tables
    _CARE_ERR = None
except Exception as _e:
    care_router, init_care_tables = (None, None)
    _CARE_ERR = f'{type(_e).__name__}: {_e}'
try:
    from app.accounts import router as account_router, init_account_tables, link_assessment, claim_token
    _ACCOUNT_ERR = None
except Exception as _e:
    account_router, init_account_tables, link_assessment, claim_token = (None, None, None, None)
    _ACCOUNT_ERR = f'{type(_e).__name__}: {_e}'
try:
    from app.hub import router as hub_router, init_hub_tables
    _HUB_ERR = None
except Exception as _e:
    hub_router, init_hub_tables = (None, None)
    _HUB_ERR = f'{type(_e).__name__}: {_e}'
app = FastAPI(title='Hypertension Risk Assessment API', version='1.0', docs_url=None, redoc_url=None, openapi_url=None)
_SITES = ['https://frontend-production-67a6.up.railway.app', os.environ.get('FRONTEND_URL', '')] + os.environ.get('ALLOWED_ORIGINS', '').split(',')
app.add_middleware(Guard)
app.add_middleware(CORSMiddleware, allow_origins=sorted({x.strip().rstrip('/') for x in _SITES if x.strip()}), allow_methods=['GET', 'POST'], allow_headers=['Authorization', 'Content-Type', 'X-Visit-Token', 'X-Rater-Code'])
for _part, _err in (('plan', _PLAN_ERR), ('diet', _DIET_ERR), ('care', _CARE_ERR), ('account', _ACCOUNT_ERR), ('hub', _HUB_ERR)):
    if _err:
        print(f'{_part} module not loaded:', _err, flush=True)

if care_router is not None:
    app.include_router(care_router)
else:

    @app.get('/care/status')
    def care_status_disabled():
        return {'care_feature': 'disabled'}
if diet_router is not None:
    app.include_router(diet_router)
else:

    @app.get('/diet/status')
    def diet_status_disabled():
        return {'diet_feature': 'disabled'}
if account_router is not None:
    app.include_router(account_router)
else:

    @app.get('/account/status')
    def account_status_disabled():
        return {'accounts': 'disabled'}
if hub_router is not None:
    app.include_router(hub_router)
else:

    @app.get('/hub/status')
    def hub_status_disabled():
        return {'hub': 'disabled'}
if plan_router is not None:
    app.include_router(plan_router)
    try:
        from app.evaluation import router as eval_router
        app.include_router(eval_router, dependencies=[Depends(require_staff)])
    except Exception as _e:
        print('evaluation module not loaded:', _e, flush=True)
else:

    @app.get('/plan/status')
    def plan_status_disabled():
        return {'plan_feature': 'disabled'}

@app.on_event('startup')
def startup():
    database.init_db()
    if init_plan_tables is not None:
        try:
            init_plan_tables()
        except Exception as e:
            print('plan tables not created:', e)
    if init_care_tables is not None:
        try:
            init_care_tables()
        except Exception as e:
            print('care tables not created:', e)
    if init_account_tables is not None:
        try:
            init_account_tables()
        except Exception as e:
            print('account tables not created:', e)
    if init_hub_tables is not None:
        try:
            init_hub_tables()
        except Exception as e:
            print('hub tables not created:', e)

def _num(lo, hi):
    return Annotated[float, Field(ge=lo, le=hi, allow_inf_nan=False)]
_Code = Annotated[int, Field(ge=0, le=99)]
_Items = Annotated[List[Annotated[str, Field(max_length=60)]], Field(max_length=30)]

class Profile(SafeModel):
    RIAGENDR: Annotated[int, Field(ge=1, le=2)]
    RIDAGEYR: _num(18, 120)
    RIDRETH3: Annotated[int, Field(ge=1, le=7)]
    INDFMPIR: _num(0, 20)
    BMXBMI: _num(5, 350)
    BMXWAIST: _num(20, 300)
    DR1TKCAL: _num(0, 20000)
    DR1TSODI: _num(0, 50000)
    DR1TPOTA: _num(0, 50000)
    DR1TPROT: _num(0, 2000)
    DR1TCARB: _num(0, 4000)
    DR1TTFAT: _num(0, 2000)
    DR1TALCO: _num(0, 1000)
    LBXSCR: Optional[_num(0.05, 30)] = None
    SMQ020: _Code
    PAQ650: _Code
    PAQ665: _Code
    ALQ121: _num(0, 999)

class Preferences(SafeModel):
    cuisine: Optional[str] = Field(default=None, max_length=60)
    constraint: Optional[str] = Field(default=None, max_length=60)
    dislikes: Optional[_Items] = None
    conditions: Optional[_Items] = None
    activities: Optional[_Items] = None
    fitness: Optional[str] = Field(default=None, max_length=30)
    grocery_budget: Optional[str] = Field(default=None, max_length=30)
    weight_kg: Optional[_num(20, 400)] = None
    height_cm: Optional[_num(60, 260)] = None

class AssessRequest(SafeModel):
    name: Optional[str] = Field(default=None, max_length=80)
    form_snapshot: Optional[dict] = None
    profile: Profile
    preferences: Optional[Preferences] = None

class UsabilityReviewRequest(SafeModel):
    scenario_label: str = Field(min_length=1, max_length=120)
    clarity_rating: int = Field(ge=1, le=5)
    relevance_rating: int = Field(ge=1, le=5)
    practicality_rating: int = Field(ge=1, le=5)
    comments: Optional[str] = Field(default='', max_length=1000)

@app.get('/health')
def health():
    return {'status': 'ok'}

@app.post('/assess', dependencies=[Depends(limited('assess', 30, 600))])
def assess(req: AssessRequest, authorization: Optional[str]=Header(default=None)):
    profile_dict = req.profile.dict()
    prefs_dict = req.preferences.dict(exclude_none=True) if req.preferences else {}
    model_profile = dict(profile_dict)
    if model_profile.get('LBXSCR') is None:
        model_profile['LBXSCR'] = 0.9 if model_profile.get('RIAGENDR') == 1 else 0.7
    risk_result = run_risk_prediction(model_profile)
    explain_result = run_explainability(model_profile)
    guidance = generate_core_guidance(explain_result['top_factors'])
    guidance = personalize_presentation(guidance, prefs_dict)
    assessment_id = database.save_assessment(profile=profile_dict, preferences=prefs_dict, risk_probability=risk_result['risk_probability'], risk_label=risk_result['risk_label'], top_factors=explain_result['top_factors'], guidance=guidance, name=req.name)
    if link_assessment is not None:
        try:
            link_assessment(assessment_id, authorization, req.form_snapshot)
        except Exception as e:
            print('could not link assessment to patient:', e)
    return {'id': assessment_id, 'claim_token': claim_token(assessment_id) if claim_token is not None else None, 'risk_probability': risk_result['risk_probability'], 'risk_label': risk_result['risk_label'], 'top_factors': explain_result['top_factors'], 'guidance': guidance, 'report_text': format_report(guidance)}

@app.get('/assessments')
def get_assessments(limit: int=Query(default=50, ge=1, le=1000), _auth: bool=Depends(require_staff)):
    return database.list_assessments(limit)

@app.get('/assessments/{assessment_id}')
def get_assessment(assessment_id: int, _auth: bool=Depends(require_staff)):
    result = database.get_assessment(assessment_id)
    if result is None:
        raise HTTPException(status_code=404, detail='Assessment not found')
    return result
SCENARIOS = [{'label': 'Scenario 1: Younger, lower-risk profile', 'preferences': {}, 'profile': {'RIAGENDR': 1, 'RIDAGEYR': 32, 'RIDRETH3': 3, 'INDFMPIR': 4.0, 'BMXBMI': 23.5, 'BMXWAIST': 82.0, 'DR1TKCAL': 2200, 'DR1TSODI': 2600, 'DR1TPOTA': 3000, 'DR1TPROT': 85, 'DR1TCARB': 260, 'DR1TTFAT': 65, 'DR1TALCO': 2, 'LBXSCR': 0.8, 'SMQ020': 2, 'PAQ650': 1, 'PAQ665': 1, 'ALQ121': 4}}, {'label': 'Scenario 2: Middle-aged, sodium-driven risk', 'preferences': {'cuisine': 'Mexican', 'activities': ['walking', 'cycling'], 'fitness': 'beginner'}, 'profile': {'RIAGENDR': 1, 'RIDAGEYR': 55, 'RIDRETH3': 4, 'INDFMPIR': 1.8, 'BMXBMI': 29.0, 'BMXWAIST': 100.0, 'DR1TKCAL': 2000, 'DR1TSODI': 4800, 'DR1TPOTA': 2300, 'DR1TPROT': 75, 'DR1TCARB': 250, 'DR1TTFAT': 80, 'DR1TALCO': 5, 'LBXSCR': 1.0, 'SMQ020': 2, 'PAQ650': 2, 'PAQ665': 2, 'ALQ121': 3}}, {'label': 'Scenario 3: Older adult, high overall risk', 'preferences': {'constraint': 'vegetarian', 'activities': ['yoga'], 'fitness': 'beginner'}, 'profile': {'RIAGENDR': 2, 'RIDAGEYR': 68, 'RIDRETH3': 3, 'INDFMPIR': 2.5, 'BMXBMI': 33.0, 'BMXWAIST': 108.0, 'DR1TKCAL': 1800, 'DR1TSODI': 3900, 'DR1TPOTA': 2000, 'DR1TPROT': 60, 'DR1TCARB': 220, 'DR1TTFAT': 70, 'DR1TALCO': 0, 'LBXSCR': 1.1, 'SMQ020': 1, 'PAQ650': 2, 'PAQ665': 2, 'ALQ121': 1}}, {'label': 'Scenario 4: Low income, diet-driven risk', 'preferences': {'cuisine': 'South Asian', 'constraint': 'vegetarian', 'conditions': [], 'activities': ['yoga', 'home', 'zumba'], 'fitness': 'beginner'}, 'profile': {'RIAGENDR': 2, 'RIDAGEYR': 45, 'RIDRETH3': 1, 'INDFMPIR': 0.6, 'BMXBMI': 27.5, 'BMXWAIST': 95.0, 'DR1TKCAL': 1700, 'DR1TSODI': 4200, 'DR1TPOTA': 1700, 'DR1TPROT': 55, 'DR1TCARB': 230, 'DR1TTFAT': 60, 'DR1TALCO': 0, 'LBXSCR': 0.9, 'SMQ020': 2, 'PAQ650': 2, 'PAQ665': 2, 'ALQ121': 0}}, {'label': 'Scenario 5: Active lifestyle, borderline risk', 'preferences': {'cuisine': 'American', 'dislikes': ['fish'], 'activities': ['gym'], 'fitness': 'active'}, 'profile': {'RIAGENDR': 1, 'RIDAGEYR': 41, 'RIDRETH3': 6, 'INDFMPIR': 3.2, 'BMXBMI': 26.0, 'BMXWAIST': 90.0, 'DR1TKCAL': 2400, 'DR1TSODI': 3400, 'DR1TPOTA': 2600, 'DR1TPROT': 95, 'DR1TCARB': 270, 'DR1TTFAT': 70, 'DR1TALCO': 6, 'LBXSCR': 1.0, 'SMQ020': 2, 'PAQ650': 1, 'PAQ665': 1, 'ALQ121': 5}}]

@app.get('/scenarios', dependencies=[Depends(limited('scenarios', 20, 600))])
def get_scenarios():
    results = []
    for s in SCENARIOS:
        risk_result = run_risk_prediction(s['profile'])
        explain_result = run_explainability(s['profile'])
        guidance = generate_core_guidance(explain_result['top_factors'])
        guidance = personalize_presentation(guidance, s['preferences'])
        results.append({'label': s['label'], 'risk_probability': risk_result['risk_probability'], 'risk_label': risk_result['risk_label'], 'guidance': guidance, 'report_text': format_report(guidance)})
    return results

@app.post('/usability-review', dependencies=[Depends(limited('usability', 10, 3600))])
def submit_review(req: UsabilityReviewRequest):
    review_id = database.save_usability_review(scenario_label=req.scenario_label, clarity=req.clarity_rating, relevance=req.relevance_rating, practicality=req.practicality_rating, comments=req.comments or '')
    return {'id': review_id, 'status': 'saved'}

@app.get('/usability-reviews')
def get_reviews(_auth: bool=Depends(require_staff)):
    return database.list_usability_reviews()

@app.get('/usability-summary')
def get_summary(_auth: bool=Depends(require_staff)):
    return database.usability_summary()
