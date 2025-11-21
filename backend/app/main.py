from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import requests
from bs4 import BeautifulSoup
import re
from typing import Optional, Dict, Any
import json

app = FastAPI()

# Disable CORS. Do not remove this for full-stack development.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Allows all origins
    allow_credentials=True,
    allow_methods=["*"],  # Allows all methods
    allow_headers=["*"],  # Allows all headers
)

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
    out_of_scope: bool = False
    out_of_scope_reason: Optional[str] = None

LAYER_DEFINITIONS = {
    0: {
        "name": "Pre-Shift",
        "name_ja": "未形成",
        "definition": "事業構造が確立せず、PMF未達で社会波及が観測ゼロの段階。",
        "criteria": {
            "revenue": "<20億円 or ARR <5億円",
            "pmf": "未達",
            "growth": "売上成長が進捗しない",
            "pivot": "ピボット/撤退/縮小",
            "impact": {
                "structure": 0,
                "system": 0,
                "culture": 0
            }
        }
    },
    1: {
        "name": "Niche Shift",
        "name_ja": "ニッチ転換",
        "definition": "特定セグメントで新しい選択肢を提供した段階。",
        "criteria": {
            "revenue": "20億円〜 or ARR 5億円〜",
            "pmf": "達成",
            "segment": "特定セグメントで選択肢化",
            "impact": {
                "structure": 1,
                "system": 0,
                "culture": 0
            }
        }
    },
    2: {
        "name": "Market Shift",
        "name_ja": "市場転換",
        "definition": "市場全体で競合選択肢として認知された段階。",
        "criteria": {
            "revenue": "100億円〜",
            "market_share": "市場で競合選択肢として認知",
            "competition": "既存プレイヤーが模倣・対抗",
            "impact": {
                "structure": 2,
                "system": 0,
                "culture": 0
            }
        }
    },
    3: {
        "name": "Industry Shift",
        "name_ja": "産業転換",
        "definition": "産業構造・商習慣・規制に影響を与えた段階。",
        "criteria": {
            "revenue": "300億円〜",
            "industry_impact": "産業構造・商習慣に影響",
            "regulation": "規制・法整備の議論を誘発",
            "impact": {
                "structure": 3,
                "system": 1,
                "culture": 0
            }
        }
    },
    4: {
        "name": "System Shift",
        "name_ja": "制度転換",
        "definition": "制度・インフラ・社会システムの変更を実現した段階。",
        "criteria": {
            "revenue": "600億円〜",
            "system_change": "制度・法律・インフラが実際に変更",
            "cross_industry": "複数産業に影響",
            "impact": {
                "structure": 3,
                "system": 2,
                "culture": 1
            }
        }
    },
    5: {
        "name": "Paradigm Shift",
        "name_ja": "規範転換",
        "definition": "社会規範・文化・生活様式そのものを塗り替えた段階。",
        "criteria": {
            "revenue": "1200億円〜",
            "behavior_change": "国内外で行動変容が持続",
            "ecosystem": "模倣産業・模倣企業がエコシステム化",
            "culture_first": "文化の変化が制度より先行",
            "category_name": "企業名がカテゴリー名化（Airbnb型など）"
        }
    }
}

def detect_language(text: str) -> str:
    """Detect if text contains Japanese characters."""
    if re.search(r'[\u3040-\u30FF\u4E00-\u9FFF]', text):
        return 'ja'
    return 'en'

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

def search_wikipedia_title(company_name: str, lang: str, headers: Dict) -> Optional[str]:
    """Search Wikipedia for the correct page title using MediaWiki API."""
    search_queries = []
    if lang == 'ja':
        search_queries = [
            f"株式会社{company_name}",
            f"{company_name}株式会社",
            f"{company_name} 企業",
            f"{company_name} (企業)",
            f"{company_name} 会社"
        ]
    else:
        search_queries = [
            f"{company_name} company",
            f"{company_name} corporation",
            f"{company_name} Inc",
            company_name
        ]
    
    for query in search_queries:
        try:
            api_url = f"https://{lang}.wikipedia.org/w/api.php"
            params = {
                'action': 'query',
                'list': 'search',
                'format': 'json',
                'srsearch': query,
                'srlimit': 3
            }
            response = requests.get(api_url, params=params, headers=headers, timeout=10)
            if response.status_code == 200:
                data = response.json()
                search_results = data.get('query', {}).get('search', [])
                for result in search_results:
                    title = result['title']
                    snippet = result.get('snippet', '').lower()
                    if any(keyword in snippet for keyword in ['企業', '会社', '株式会社', 'company', 'corporation', 'startup', 'business', '創業', 'founded']):
                        return title
                if search_results:
                    return search_results[0]['title']
        except Exception as e:
            print(f"Wikipedia search API failed for {query}: {e}")
    
    return None

def search_company_info(company_name: str) -> Dict[str, Any]:
    """
    Search for company information on the web.
    This function performs web searches to gather information about the startup.
    """
    info = {
        "founded_year": None,
        "revenue": None,
        "description": "",
        "market_impact": "",
        "industry_impact": "",
        "cultural_impact": "",
        "data_source": None
    }
    
    try:
        lang = detect_language(company_name)
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36'
        }
        
        wiki_langs = [lang, 'en' if lang == 'ja' else 'ja']
        
        for wiki_lang in wiki_langs:
            if info["founded_year"] and info["revenue"]:
                break
            
            page_title = search_wikipedia_title(company_name, wiki_lang, headers)
            if not page_title:
                continue
            
            wiki_url = f"https://{wiki_lang}.wikipedia.org/wiki/{page_title.replace(' ', '_')}"
            try:
                response = requests.get(wiki_url, headers=headers, timeout=10)
                if response.status_code == 200:
                    soup = BeautifulSoup(response.text, 'html.parser')
                    
                    infobox = soup.find('table', {'class': 'infobox'})
                    if infobox:
                        rows = infobox.find_all('tr')
                        for row in rows:
                            header = row.find('th')
                            if header:
                                header_text = header.get_text().strip()
                                header_lower = header_text.lower()
                                
                                if not info["founded_year"]:
                                    if any(keyword in header_lower for keyword in ['founded', 'established', '設立', '創業']):
                                        data = row.find('td')
                                        if data:
                                            text = data.get_text()
                                            years = re.findall(r'\b(19\d{2}|20\d{2})\b', text)
                                            if years:
                                                info["founded_year"] = int(years[0])
                                
                                if not info["revenue"]:
                                    if any(keyword in header_lower for keyword in ['revenue', '売上', '売上高', '連結売上', '売上収益', '営業収益', '収益']):
                                        data = row.find('td')
                                        if data:
                                            revenue_text = data.get_text().strip()
                                            info["revenue"] = revenue_text
                                            info["data_source"] = f"Wikipedia ({wiki_lang})"
                    
                    if not info["revenue"]:
                        wikitables = soup.find_all('table', {'class': 'wikitable'})
                        for table in wikitables:
                            rows = table.find_all('tr')
                            for row in rows:
                                cells = row.find_all(['th', 'td'])
                                for i, cell in enumerate(cells):
                                    cell_text = cell.get_text().strip().lower()
                                    if any(keyword in cell_text for keyword in ['売上高', '売上収益', '営業収益', '連結売上', 'revenue']):
                                        if i + 1 < len(cells):
                                            revenue_text = cells[i + 1].get_text().strip()
                                            if revenue_text and re.search(r'\d', revenue_text):
                                                info["revenue"] = revenue_text
                                                info["data_source"] = f"Wikipedia table ({wiki_lang})"
                                                break
                                if info["revenue"]:
                                    break
                            if info["revenue"]:
                                break
                    
                    if not info["description"]:
                        paragraphs = soup.find_all('p')
                        for para in paragraphs:
                            text = para.get_text().strip()
                            if len(text) > 100:
                                info["description"] = text[:500]
                                break
            except Exception as e:
                print(f"Wikipedia ({wiki_lang}) page fetch failed: {e}")
            
    except Exception as e:
        print(f"Error searching for company info: {e}")
    
    return info

def classify_layer(company_name: str, info: Dict[str, Any]) -> tuple[int, str, Dict[str, str]]:
    """
    Classify the company into a layer based on the gathered information.
    Returns: (layer_number, reasoning, criteria_met)
    """
    
    if info["founded_year"] and info["founded_year"] < 1990:
        return 0, f"対象外: 本フレームワークは1990年以降創業のスタートアップのみ対象です。{company_name}は{info['founded_year']}年創業のため、このフレームワークでは評価できません。", {}
    
    revenue_value_jpy = 0
    if info["revenue"]:
        revenue_text = info["revenue"]
        
        jp_revenue = parse_japanese_revenue(revenue_text)
        if jp_revenue is not None:
            revenue_value_jpy = jp_revenue * 100
        else:
            revenue_lower = revenue_text.lower()
            numbers = re.findall(r'[\d.]+', revenue_lower)
            if numbers:
                value = float(numbers[0])
                if 'trillion' in revenue_lower:
                    revenue_value_jpy = value * 1000000 * 100  # 1 trillion USD = 100 trillion JPY = 1M億円
                elif 'billion' in revenue_lower:
                    revenue_value_jpy = value * 1000 * 100  # 1 billion USD = 100 billion JPY = 100K億円 = 10万億円
                elif 'million' in revenue_lower:
                    revenue_value_jpy = value * 100  # 1 million USD = 100 million JPY = 1億円
    
    criteria_met = {}
    reasoning = f"{company_name}について、ウェブ検索から収集した情報に基づいて分析しました。"
    
    if info["founded_year"]:
        reasoning += f"{info['founded_year']}年創業。"
    
    if info["revenue"]:
        reasoning += f"売上は{info['revenue']}。"
        criteria_met["revenue"] = info["revenue"]
    
    layer = 0
    
    if not info["revenue"] or revenue_value_jpy == 0:
        layer = 0
        reasoning += "売上情報が取得できなかったため、正確な分類ができません。"
        criteria_met["data_status"] = "売上データ不足"
    elif revenue_value_jpy >= 120000:
        layer = 5
        reasoning += "売上規模から、社会規範・文化・生活様式に影響を与えるレベルと推定されます。"
        criteria_met["behavior_change"] = "大規模な売上から推定される広範な影響"
    elif revenue_value_jpy >= 60000:
        layer = 4
        reasoning += "売上規模から、制度・インフラ・社会システムに影響を与えるレベルと推定されます。"
        criteria_met["system_change"] = "大規模な売上から推定される制度への影響"
    elif revenue_value_jpy >= 30000:
        layer = 3
        reasoning += "売上規模から、産業構造・商習慣に影響を与えるレベルと推定されます。"
        criteria_met["industry_impact"] = "売上規模から推定される産業への影響"
    elif revenue_value_jpy >= 10000:
        layer = 2
        reasoning += "売上規模から、市場全体で競合選択肢として認知されるレベルと推定されます。"
        criteria_met["market_share"] = "売上規模から推定される市場での認知"
    elif revenue_value_jpy >= 2000:
        layer = 1
        reasoning += "売上規模から、特定セグメントで新しい選択肢を提供するレベルと推定されます。"
        criteria_met["segment"] = "売上規模から推定されるニッチ市場での地位"
    else:
        layer = 0
        reasoning += "売上規模が20億円未満のため、PMF達成前または初期段階と推定されます。"
        criteria_met["pmf"] = "未達または初期段階"
    
    if info["description"]:
        reasoning += f"\n\n事業概要: {info['description'][:300]}"
    
    reasoning += f"\n\n注意: この分析は自動ウェブ検索により収集した限られた情報に基づいています。より正確な評価には、詳細な企業調査が必要です。"
    
    return layer, reasoning, criteria_met

@app.get("/healthz")
async def healthz():
    return {"status": "ok"}

@app.post("/api/analyze", response_model=AnalyzeResponse)
async def analyze_company(request: AnalyzeRequest):
    """
    Analyze a company and classify it into a Paradigm Shift layer.
    This endpoint searches for company information on the web and performs classification.
    """
    try:
        company_name = request.company_name.strip()
        
        if not company_name:
            raise HTTPException(status_code=400, detail="Company name is required")
        
        info = search_company_info(company_name)
        
        layer, reasoning, criteria_met = classify_layer(company_name, info)
        
        out_of_scope = False
        out_of_scope_reason = None
        if info["founded_year"] and info["founded_year"] < 1990:
            out_of_scope = True
            out_of_scope_reason = f"本フレームワークは1990年以降創業のスタートアップのみ対象です。{company_name}は{info['founded_year']}年創業のため、このフレームワークでは評価できません。"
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
            founded_year=info["founded_year"],
            revenue=info["revenue"],
            out_of_scope=out_of_scope,
            out_of_scope_reason=out_of_scope_reason
        )
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error analyzing company: {str(e)}")
