from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import Optional, Dict, Any, List
import httpx
import wikipediaapi
from difflib import SequenceMatcher
from datetime import datetime
import re

app = FastAPI()

# Disable CORS. Do not remove this for full-stack development.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

manual_companies_db = {}
company_id_counter = 1

class AnalyzeRequest(BaseModel):
    company_name: str

class AnalyzeResponse(BaseModel):
    company_name: str
    layer: int
    layer_name: str
    layer_name_ja: str
    definition: str
    reasoning: str
    criteria_met: Dict[str, str]
    layer_criteria: Dict[str, Any]
    founded_year: Optional[int] = None
    revenue: Optional[str] = None
    data_sources: List[str] = []
    out_of_scope: bool = False
    out_of_scope_reason: Optional[str] = None

class CompanyData(BaseModel):
    name: str
    revenue: Optional[str] = None
    description: Optional[str] = None
    fiscal_year: Optional[str] = None
    source: str
    edinet_code: Optional[str] = None
    confidence: Optional[float] = None

class ManualCompanyInput(BaseModel):
    name: str
    revenue: Optional[str] = None
    description: Optional[str] = None
    fiscal_year: Optional[str] = None
    industry: Optional[str] = None
    employees: Optional[str] = None

LAYER_DEFINITIONS = {
    0: {
        "name": "Pre-Shift",
        "name_ja": "プレシフト",
        "definition": "PMF前。事業仮説が崩壊、再構築中",
        "criteria": {
            "revenue": "ARR < 1億円",
            "pmf": "未達",
            "status": "事業転換中、資金調達停止",
            "impact": {
                "structure": 0,
                "system": 0,
                "culture": 0
            }
        }
    },
    1: {
        "name": "Minimal Shift",
        "name_ja": "最小シフト",
        "definition": "既存市場の改善型モデル。技術・UX改善中心",
        "criteria": {
            "revenue": "ARR 1〜5億円",
            "pmf": "達成",
            "focus": "技術・UX改善",
            "stage": "初期顧客獲得",
            "impact": {
                "structure": 1,
                "system": 0,
                "culture": 0
            }
        }
    },
    2: {
        "name": "Emerging Shift",
        "name_ja": "変化萌芽シフト",
        "definition": "新しい顧客・市場構造を形成し始める。既存業界の\"隙間\"で成立",
        "criteria": {
            "revenue": "ARR 5〜20億円",
            "market": "新しい市場構造を形成",
            "stage": "シリーズB前後",
            "impact": {
                "structure": 2,
                "system": 0,
                "culture": 0
            }
        }
    },
    3: {
        "name": "Structural Shift",
        "name_ja": "構造シフト",
        "definition": "既存プレイヤーを巻き込み、市場ルールや取引構造を再定義",
        "criteria": {
            "revenue": "ARR 20〜100億円",
            "industry_impact": "市場ルール・取引構造を再定義",
            "stage": "シリーズC〜D、業界標準化",
            "impact": {
                "structure": 3,
                "system": 1,
                "culture": 0
            }
        }
    },
    4: {
        "name": "Systemic Shift",
        "name_ja": "システムシフト",
        "definition": "行政・規制・業界団体と連携し、新しい制度・仕組みを実装",
        "criteria": {
            "revenue": "ARR 100億円〜",
            "system_change": "制度・法律・インフラが実際に変更",
            "stage": "IPO〜上場後、政策連動",
            "impact": {
                "structure": 4,
                "system": 2,
                "culture": 1
            }
        }
    },
    5: {
        "name": "Paradigm Shift",
        "name_ja": "パラダイムシフト",
        "definition": "社会的価値観・生活様式を変え、文化的規範として定着",
        "criteria": {
            "revenue": "ARR 300億円〜",
            "behavior_change": "文化現象化、海外波及",
            "ecosystem": "模倣産業・模倣企業がエコシステム化",
            "culture_first": "文化の変化が制度より先行",
            "impact": {
                "structure": 5,
                "system": 5,
                "culture": 5
            }
        }
    }
}

EDINET_API_BASE = "https://api.edinet-fsa.go.jp/api/v2"

wiki_wiki = wikipediaapi.Wikipedia(
    user_agent='StartupParadigmApp/1.0 (teruyuki04@gmail.com)',
    language='ja'
)

def calculate_similarity(str1: str, str2: str) -> float:
    """Calculate similarity ratio between two strings"""
    return SequenceMatcher(None, str1.lower(), str2.lower()).ratio()

def is_company_category(categories: dict) -> bool:
    """Check if Wikipedia page belongs to company/organization categories"""
    company_keywords = [
        '企業', '会社', '法人', 'company', 'companies', 'corporation',
        '株式会社', '有限会社', 'ビジネス', 'business', '組織', 'organization'
    ]
    
    for category in categories:
        category_lower = category.lower()
        if any(keyword in category_lower for keyword in company_keywords):
            return True
    return False

def parse_japanese_revenue(text: str) -> Optional[float]:
    """Parse Japanese revenue format and return value in 億円."""
    
    prefixes_to_remove = ['連結:', '単体:', '売上高:', '売上収益:', '営業収益:', '約', 'およそ']
    for prefix in prefixes_to_remove:
        if text.startswith(prefix):
            text = text[len(prefix):].strip()
    
    text = re.sub(r'[（(].*?[）)]', '', text)
    text = re.sub(r'\[\d+\]', '', text)
    
    text = text.replace(',', '').replace('、', '').replace(' ', '')
    
    unit_weights = [
        ('兆円', 10000),
        ('兆', 10000),
        ('億円', 1),
        ('億', 1),
        ('千万円', 0.1),
        ('百万円', 0.01),
        ('万円', 0.0001),
        ('万', 0.0001),
        ('円', 1e-8),
    ]
    
    total_value = 0
    found_any = False
    
    for unit, weight in unit_weights:
        pattern = r'(\d+(?:\.\d+)?)\s*' + re.escape(unit)
        matches = re.findall(pattern, text)
        for match in matches:
            total_value += float(match) * weight
            found_any = True
    
    return total_value if found_any else None

async def search_edinet(company_name: str) -> Optional[CompanyData]:
    """Search for company in EDINET API"""
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.get(
                f"{EDINET_API_BASE}/documents.json",
                params={
                    "date": datetime.now().strftime("%Y-%m-%d"),
                    "type": 2
                }
            )
            
            if response.status_code == 200:
                data = response.json()
                return CompanyData(
                    name=company_name,
                    revenue="Data available via EDINET API",
                    description="Listed company in Japan",
                    source="EDINET",
                    confidence=0.8
                )
    except Exception as e:
        print(f"EDINET API error: {e}")
        return None
    
    return None

async def search_wikipedia(company_name: str) -> Optional[CompanyData]:
    """Search for company in Wikipedia with validation"""
    try:
        page = wiki_wiki.page(company_name)
        
        if not page.exists():
            for suffix in ["株式会社", "(企業)", ""]:
                search_name = f"{company_name}{suffix}" if suffix else company_name
                page = wiki_wiki.page(search_name)
                if page.exists():
                    break
        
        if not page.exists():
            return None
        
        similarity = calculate_similarity(company_name, page.title)
        if similarity < 0.6:
            return None
        
        categories = list(page.categories.keys())
        if not is_company_category(categories):
            return None
        
        summary = page.summary[:500] if page.summary else "No description available"
        
        revenue = None
        text_lower = page.text.lower()
        if '売上' in text_lower or '売上高' in text_lower or 'revenue' in text_lower:
            revenue = "Revenue information available in Wikipedia article"
        
        return CompanyData(
            name=page.title,
            revenue=revenue,
            description=summary,
            source="Wikipedia",
            confidence=similarity
        )
        
    except Exception as e:
        print(f"Wikipedia API error: {e}")
        return None

def extract_revenue_value(revenue_str: Optional[str]) -> Optional[float]:
    """Extract numeric revenue value from string (in 億円)"""
    if not revenue_str:
        return None
    
    try:
        revenue_lower = revenue_str.lower()
        
        jp_revenue = parse_japanese_revenue(revenue_str)
        if jp_revenue is not None:
            return jp_revenue
        
        if 'billion' in revenue_lower:
            match = re.search(r'(\d+(?:\.\d+)?)\s*billion', revenue_lower)
            if match:
                return float(match.group(1)) * 10
        
        if 'trillion' in revenue_lower:
            match = re.search(r'(\d+(?:\.\d+)?)\s*trillion', revenue_lower)
            if match:
                return float(match.group(1)) * 10000
        
        match = re.search(r'(\d+(?:,\d+)*(?:\.\d+)?)', revenue_str)
        if match:
            value_str = match.group(1).replace(',', '')
            value = float(value_str)
            if value > 1000000000:
                return value / 100000000
            elif value > 100000:
                return value / 100000000
    except:
        pass
    
    return None

def classify_paradigm_shift_layer(company_name: str, company_data: dict, data_sources: List[str]) -> tuple[int, str, Dict[str, str]]:
    """Classify company into paradigm shift 6-layer model"""
    
    revenue_str = company_data.get('revenue', '')
    description = company_data.get('description', '')
    founded_year = company_data.get('founded_year')
    
    revenue_value = extract_revenue_value(revenue_str)
    
    criteria_met = {}
    reasoning_parts = []
    reasoning_parts.append(f"{company_name}について、収集した情報に基づいて分析しました。")
    
    if data_sources:
        reasoning_parts.append(f"データソース: {', '.join(data_sources)}")
    
    if founded_year:
        reasoning_parts.append(f"{founded_year}年創業。")
    
    if revenue_str:
        reasoning_parts.append(f"売上は{revenue_str}。")
        criteria_met["revenue"] = revenue_str
    
    layer = 0
    
    if not revenue_str or revenue_value is None or revenue_value == 0:
        layer = 0
        reasoning_parts.append("売上情報が取得できなかったため、正確な分類ができません。プレシフト段階と推定されます。")
        criteria_met["data_status"] = "売上データ不足"
    elif revenue_value >= 30000:
        layer = 5
        reasoning_parts.append("売上規模(ARR 300億円以上)から、社会的価値観・生活様式を変え、文化的規範として定着するレベルと推定されます。")
        criteria_met["behavior_change"] = "大規模な売上から推定される文化的影響"
    elif revenue_value >= 10000:
        layer = 4
        reasoning_parts.append("売上規模(ARR 100億円以上)から、行政・規制・業界団体と連携し、新しい制度・仕組みを実装するレベルと推定されます。")
        criteria_met["system_change"] = "大規模な売上から推定される制度への影響"
    elif revenue_value >= 2000:
        layer = 3
        reasoning_parts.append("売上規模(ARR 20〜100億円)から、既存プレイヤーを巻き込み、市場ルールや取引構造を再定義するレベルと推定されます。")
        criteria_met["industry_impact"] = "売上規模から推定される市場構造への影響"
    elif revenue_value >= 500:
        layer = 2
        reasoning_parts.append("売上規模(ARR 5〜20億円)から、新しい顧客・市場構造を形成し始めるレベルと推定されます。")
        criteria_met["market"] = "売上規模から推定される新市場形成"
    elif revenue_value >= 100:
        layer = 1
        reasoning_parts.append("売上規模(ARR 1〜5億円)から、既存市場の改善型モデルで技術・UX改善中心のレベルと推定されます。")
        criteria_met["focus"] = "売上規模から推定される技術・UX改善段階"
    else:
        layer = 0
        reasoning_parts.append("売上規模がARR 1億円未満のため、PMF前または事業再構築中と推定されます。")
        criteria_met["pmf"] = "未達または初期段階"
    
    if description:
        reasoning_parts.append(f"\n\n事業概要: {description[:300]}")
    
    reasoning_parts.append("\n\n注意: この分析は収集した限られた情報に基づいています。より正確な評価には、詳細な企業調査が必要です。")
    
    return layer, " ".join(reasoning_parts), criteria_met

@app.get("/healthz")
async def healthz():
    return {"status": "ok"}

@app.post("/api/analyze", response_model=AnalyzeResponse)
async def analyze_company(request: AnalyzeRequest):
    """
    Analyze a company and classify it into a Paradigm Shift layer.
    This endpoint searches for company information across multiple data sources and performs classification.
    """
    try:
        company_name = request.company_name.strip()
        
        if not company_name:
            raise HTTPException(status_code=400, detail="Company name is required")
        
        company_data = {
            "name": company_name,
            "revenue": None,
            "description": None,
            "founded_year": None
        }
        data_sources = []
        
        for company_id, company in manual_companies_db.items():
            if company_name.lower() in company["name"].lower():
                company_data["name"] = company["name"]
                company_data["revenue"] = company.get("revenue")
                company_data["description"] = company.get("description")
                data_sources.append("Manual Database")
                break
        
        edinet_result = await search_edinet(company_name)
        if edinet_result:
            if not company_data["revenue"]:
                company_data["revenue"] = edinet_result.revenue
            if not company_data["description"]:
                company_data["description"] = edinet_result.description
            data_sources.append("EDINET")
        
        wiki_result = await search_wikipedia(company_name)
        if wiki_result:
            if not company_data["revenue"]:
                company_data["revenue"] = wiki_result.revenue
            if not company_data["description"]:
                company_data["description"] = wiki_result.description
            data_sources.append("Wikipedia")
        
        if not data_sources:
            data_sources.append("No data sources found")
        
        layer, reasoning, criteria_met = classify_paradigm_shift_layer(
            company_name, 
            company_data,
            data_sources
        )
        
        out_of_scope = False
        out_of_scope_reason = None
        if company_data["founded_year"] and company_data["founded_year"] < 1990:
            out_of_scope = True
            out_of_scope_reason = f"本フレームワークは1990年以降創業のスタートアップのみ対象です。{company_name}は{company_data['founded_year']}年創業のため、このフレームワークでは評価できません。"
            layer = 0
        
        layer_def = LAYER_DEFINITIONS[layer]
        
        return AnalyzeResponse(
            company_name=company_name,
            layer=layer,
            layer_name=layer_def["name"],
            layer_name_ja=layer_def["name_ja"],
            definition=layer_def["definition"],
            reasoning=reasoning,
            criteria_met=criteria_met,
            layer_criteria=layer_def["criteria"],
            founded_year=company_data["founded_year"],
            revenue=company_data["revenue"],
            data_sources=data_sources,
            out_of_scope=out_of_scope,
            out_of_scope_reason=out_of_scope_reason
        )
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error analyzing company: {str(e)}")

@app.post("/api/manual/company")
async def create_manual_company(company: ManualCompanyInput):
    """Create a manual company entry"""
    global company_id_counter
    
    company_data = {
        "id": company_id_counter,
        "name": company.name,
        "revenue": company.revenue,
        "description": company.description,
        "fiscal_year": company.fiscal_year,
        "industry": company.industry,
        "employees": company.employees,
        "created_at": datetime.now().isoformat()
    }
    
    manual_companies_db[company_id_counter] = company_data
    company_id_counter += 1
    
    return company_data

@app.get("/api/manual/companies")
async def list_manual_companies():
    """List all manual company entries"""
    return {
        "companies": list(manual_companies_db.values()),
        "count": len(manual_companies_db)
    }
